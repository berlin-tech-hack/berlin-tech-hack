import json
import logging
import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, cli, inference
from livekit.plugins import gradium, silero

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / '.env')
from arbio_integration import PROMPT, TurnPoster, arbio_tools, arbio_llm

logger = logging.getLogger('gemini-phone-agent')
server = AgentServer()


def demo_guest_surnames() -> list[str]:
    """Bias demo STT toward surnames for stays active at the snapshot time."""
    try:
        snapshot = json.loads((ROOT.parent / 'data' / '_meta.json').read_text())['snapshotAt'][:10]
        reservations = json.loads((ROOT.parent / 'data' / 'reservations.json').read_text())
        return sorted({
            reservation['guest']['lastName']
            for reservation in reservations
            if reservation.get('isCurrent') is True
            and reservation.get('lifecycleState') not in ('completed', 'cancelled', 'canceled')
            and reservation.get('arrivalDate', '') <= snapshot <= reservation.get('departureDate', '')
            and reservation.get('guest', {}).get('lastName')
        })
    except (OSError, KeyError, TypeError, ValueError):
        logger.warning('Could not load demo guest surnames for speech recognition')
        return []


def required(name: str) -> str:
    value = os.getenv(name, '').strip()
    if not value:
        raise ValueError(f'Missing {name} in .env')
    return value


def build_llm():
    return arbio_llm()


def build_tts():
    # Preserve the direct Gradium integration verified in the telephone logs.
    tts = gradium.TTS(model_name=os.getenv('GRADIUM_MODEL', 'default'),
                      voice_id=os.getenv('GRADIUM_VOICE', '4SZHfMpw-p46Ywgs'),
                      api_key=required('GRADIUM_API_KEY'))

    @tts.on('metrics_collected')
    def on_metrics(metrics):
        logger.info('GRADIUM TTS | Characters: %s | TTFB: %.3fs | Audio duration: %.3fs',
                    metrics.characters_count, metrics.ttfb, metrics.audio_duration)
    logger.info('Using direct Gradium TTS plugin')
    return tts


class PhoneAssistant(Agent):
    def __init__(self, call_id):
        super().__init__(instructions=PROMPT, tools=arbio_tools(call_id))

    async def on_enter(self):
        self.session.say(os.getenv('GREETING', "Hi, you've reached Arbio Customer Support. How can I help you today?"))


@server.rtc_session(agent_name=os.getenv('AGENT_NAME', 'arbio-python-agent'))
async def answer_call(ctx: JobContext):
    logger.info('Starting Arbio agent session')
    stt_model = os.getenv('STT_MODEL', 'deepgram/nova-3-general')
    stt_options = {'extra_kwargs': {'numerals': True}} if stt_model.startswith('deepgram/') else {}
    session = AgentSession(
        stt=inference.STT(model=stt_model, language=os.getenv('LANGUAGE', 'en'), **stt_options),
        llm=build_llm(),
        tts=build_tts(),
        vad=silero.VAD.load(),
        stt_context_options={'keyterms': demo_guest_surnames()},
    )
    # One id for the live call, tools and transcript, so the dashboard follows the same record end to end.
    call_id = uuid.uuid4().hex
    turns = TurnPoster(call_id)

    @session.on('conversation_item_added')
    def on_item(event):
        turns.add(getattr(event.item, 'role', None), getattr(event.item, 'text_content', None))

    @session.on('close')
    def on_close(event):
        turns.finish()

    await session.start(agent=PhoneAssistant(call_id), room=ctx.room)
    await ctx.connect()


if __name__ == '__main__':
    # download-files and help work even before credentials are configured.
    cli.run_app(server)
