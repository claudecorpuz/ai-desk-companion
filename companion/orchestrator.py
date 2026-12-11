import asyncio
from contextlib import aclosing

from companion.audio.base import AudioIn, AudioOut
from companion.audio.samples import tone
from companion.brain.base import Brain, Turn
from companion.brain.reply import TagSplitter
from companion.brain.sentences import SentenceSplitter
from companion.config import AppConfig
from companion.ears.base import SpeechToText
from companion.ears.wake import WakeWord
from companion.events import (EventBus, Greet, HeardNothing, Problem, ReplyDone, ReplySentence,
                              State, StateChanged, UserSaid, WakeHeard)
from companion.mouth.base import Speech, TextToSpeech

BEEP_MS = 120
RETRY_FIRST_S = 1.0   # after a problem, wait this long before listening again
RETRY_MAX_S = 10.0    # ...doubling each time the same problem repeats, up to this
SORRY = "Sorry, I couldn't come up with an answer just then. Try me again in a moment."

# How each message was heard, told to the brain so it can apply its [ignore] rule
HEARD_VIA = {"wake": "(wake word)", "follow_up": "(follow-up)", "camera": "(camera)"}


class Orchestrator:
    """Runs the conversation: idle -> listening -> thinking -> speaking -> follow-up.

    It owns the state machine and publishes events. The parts it drives (mic,
    wake word, ears, brain, mouth, speaker) never call each other.
    """

    def __init__(self, config: AppConfig, bus: EventBus, mic: AudioIn, speaker: AudioOut,
                 wake: WakeWord, stt: SpeechToText, brain: Brain, tts: TextToSpeech):
        self.config = config
        self.bus = bus
        self.mic, self.speaker = mic, speaker
        self.wake, self.stt, self.brain, self.tts = wake, stt, brain, tts
        self.history: list[Turn] = []
        self.state: State | None = None
        self.rate = config.audio.sample_rate
        self.beep = tone(880, BEEP_MS, self.rate)
        self._greet: str | None = None    # someone vision would like July to say hello to
        self._greet_ready = asyncio.Event()
        bus.subscribe(Greet, self._on_greet)

    def _on_greet(self, event: Greet) -> None:
        """Only while idle: mid-conversation, a hello would interrupt."""
        if self.state == State.IDLE:
            self._greet = event.name
            self._greet_ready.set()

    def _set_state(self, state: State) -> None:
        if state != self.state:
            self.state = state
            self.bus.publish(StateChanged(state))

    async def run(self, turns: int | None = None) -> None:
        """Talk forever (or for a number of turns, for tests)."""
        via = "wake"
        done = 0
        last_error, wait = None, RETRY_FIRST_S
        while turns is None or done < turns:
            done += 1
            try:
                via = await self._one_turn(via)
                last_error, wait = None, RETRY_FIRST_S
            except Exception as error:
                # Never crash July: report it, and go back to waiting for the wake word.
                # The same problem again (e.g. the mic is unplugged) is reported once, and
                # each retry waits twice as long, up to RETRY_MAX_S.
                if str(error) != last_error:
                    self.bus.publish(Problem("conversation", str(error)))
                    last_error, wait = str(error), RETRY_FIRST_S
                via = "wake"
                await asyncio.sleep(wait)
                wait = min(wait * 2, RETRY_MAX_S)

    async def _one_turn(self, via: str) -> str:
        """Listen once and reply. Returns how the next turn starts: "wake" or "follow_up"."""
        # The mic is open only while listening. Closing it while July speaks means the
        # follow-up window never hears his own voice still waiting in the mic's queue.
        greet: str | None = None
        async with aclosing(self.mic.frames()) as frames:
            if via == "wake":
                # Forget any old hello request BEFORE saying we're idle: vision may ask for
                # one the moment it hears July is idle, and that request must survive
                self._greet, self._greet_ready = None, asyncio.Event()
                self._set_state(State.IDLE)
                score = await self._wake_or_greet(frames)
                if score is None:  # vision asked for a hello before anyone said the wake word
                    greet = self._greet
                else:
                    self.bus.publish(WakeHeard(score))
                    if self.config.conversation.beep:
                        await self._beep(frames)
            elif self.config.conversation.follow_up_seconds == 0:
                return "wake"

            if greet is None:
                self._set_state(State.LISTENING)
                timeout = self.config.conversation.follow_up_seconds if via == "follow_up" else None
                heard = await self.stt.listen(frames, self.rate, start_timeout_s=timeout)

        if greet is not None:  # the mic is closed again: July speaks first
            replied = await self._reply(f"{greet.capitalize()} just came into view.", "camera")
            return "follow_up" if replied else "wake"  # leave room for an answer
        if not heard.text.strip():
            if via == "wake":  # after a follow-up window, silence is normal: say nothing
                self.bus.publish(HeardNothing(heard.audio_seconds, heard.note))
            return "wake"  # nothing said: back to waiting for the wake word
        self.bus.publish(UserSaid(heard.text, heard.language, via))
        replied = await self._reply(heard.text, via)
        return "follow_up" if replied else "wake"

    async def _wake_or_greet(self, frames) -> float | None:
        """Wait for the wake word, or for vision to ask for a hello, whichever comes first.
        Returns the wake word's score, or None for a hello.

        Two tasks race, like Task.WhenAny in C#; the loser is cancelled."""
        wake = asyncio.create_task(self.wake.wait(frames))
        greet = asyncio.create_task(self._greet_ready.wait())
        try:
            done, _ = await asyncio.wait({wake, greet}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (wake, greet):
                task.cancel()
            await asyncio.gather(wake, greet, return_exceptions=True)  # let them finish cancelling
        if wake in done and not wake.cancelled() and wake.exception() is None:
            return wake.result()
        if wake in done:
            raise wake.exception()  # the wake word failed (e.g. no mic): the usual retry
        return None

    async def _beep(self, frames) -> None:
        await self.speaker.play(self.beep, self.rate)
        # The mic heard the beep too: skip those frames so speech-to-text doesn't
        for _ in range(BEEP_MS // self.config.audio.frame_ms + 2):
            await anext(frames)

    async def _reply(self, text: str, via: str) -> bool:
        """Ask the brain and speak its reply sentence by sentence. True if July spoke."""
        self.history.append(Turn("user", f"{HEARD_VIA[via]} {text}"))
        self._set_state(State.THINKING)

        tags = TagSplitter(self.config.persona.moods, self.config.persona.langs)
        splitter = SentenceSplitter()
        sentences: asyncio.Queue[tuple[str, str] | None] = asyncio.Queue()
        speeches: asyncio.Queue[Speech | None] = asyncio.Queue()
        # An assembly line: the brain writes sentences, one worker turns them into
        # audio, another plays it. Sentence 2 is being made while sentence 1 plays.
        workers = [
            asyncio.create_task(self._synthesize_worker(sentences, speeches)),
            asyncio.create_task(self._play_worker(speeches)),
        ]
        raw: list[str] = []
        spoken = 0

        def queue(sentence_list: list[str]) -> None:
            nonlocal spoken
            for sentence in sentence_list:
                self.bus.publish(ReplySentence(sentence, tags.tag.mood, tags.tag.lang))
                sentences.put_nowait((sentence, tags.tag.lang))
                spoken += 1

        try:
            async for piece in self.brain.think(self.history):
                raw.append(piece)
                queue(splitter.feed(tags.feed(piece)))
            queue(splitter.feed(tags.finish()) + splitter.finish())
            self.history.append(Turn("assistant", "".join(raw)))
        except Exception as error:
            self.bus.publish(Problem("brain", str(error)))
            self.history.pop()  # forget the question we couldn't answer
            if spoken == 0:
                sentences.put_nowait((SORRY, "en"))
        finally:
            await sentences.put(None)  # tell the workers there's nothing more
            await asyncio.gather(*workers)

        keep = self.config.brain.history_turns * 2  # a turn = your line + July's reply
        del self.history[: max(0, len(self.history) - keep)]

        tag = tags.tag
        self.bus.publish(ReplyDone(tag.mood if tag else "neutral", bool(tag and tag.ignore)))
        return spoken > 0 and not (tag and tag.ignore)

    async def _synthesize_worker(self, sentences: asyncio.Queue, speeches: asyncio.Queue) -> None:
        while (item := await sentences.get()) is not None:
            sentence, lang = item
            try:
                await speeches.put(await self.tts.synthesize(sentence, lang))
            except Exception as error:
                self.bus.publish(Problem("mouth", str(error)))
        await speeches.put(None)

    async def _play_worker(self, speeches: asyncio.Queue) -> None:
        while (speech := await speeches.get()) is not None:
            self._set_state(State.SPEAKING)
            await self.speaker.play(speech.samples, speech.sample_rate)
