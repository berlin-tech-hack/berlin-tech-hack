import asyncio
import json
import logging
import os
import secrets
import telemetry
from copilot import Copilot, StaffData
from detectors import run_detectors
from replay import Replay
from threading import RLock, Thread
from mcp.server.fastmcp import FastMCP, Context
from starlette.requests import Request
from zoneinfo import ZoneInfo
from starlette.responses import JSONResponse, Response
from board import BoardStore, KINDS, ids_resolver, person
from case_store import CaseStore
from chat import Chat
from config import BOARD_SNAPSHOT, CASE_DB, DATA, db, required
from incidents import KnownIncidents
from operations import Operations
from repository import Repository
from staff_http import allowed_origins, foreign_origin, json_object
from voice import Voice, browser_call

logging.basicConfig(level=logging.INFO)
log=logging.getLogger('arbio-mcp')
server=FastMCP('Arbio Guest Operations',host='127.0.0.1',port=int(os.getenv('MCP_PORT','8000')),stateless_http=True,json_response=True)
ops=None
board=None
replay=None
lock=RLock()


def browser_headers(request):
    origin=request.headers.get('origin','')
    headers={'Cache-Control':'no-store'}
    if origin in allowed_origins():
        headers.update({
            'Access-Control-Allow-Origin':origin,
            'Access-Control-Allow-Methods':'GET, POST, OPTIONS',
            'Access-Control-Allow-Headers':'Content-Type',
            'Vary':'Origin',
        })
    return headers

def access(ctx: Context):
    # Headers originate in the LiveKit worker, not tool arguments controlled by Gemini.
    request=ctx.request_context.request
    headers=getattr(request,'headers',{}) or {}
    if not secrets.compare_digest(headers.get('authorization',''), 'Bearer '+required('MCP_API_TOKEN')):
        raise ValueError('Unauthorized MCP client')
    call_id=headers.get('x-arbio-call-id','')
    if len(call_id)!=32 or any(c not in '0123456789abcdef' for c in call_id):
        raise ValueError('Missing or invalid call identifier')
    return call_id

@server.tool()
@telemetry.traced
def verify_guest(booking_reference: str, last_name: str, ctx: Context) -> dict:
    """Match a confirmed, complete mock booking reference and exact surname. Never call with a partial reference, inferred surname, or guessed spelling. After a mismatch, ask the caller to spell and confirm both values before one retry. Demo only."""
    call_id=access(ctx)
    with lock: result=ops.verify(call_id,booking_reference,last_name)
    log.info('verify_guest ok=%s',result.get('ok')); return result

@server.tool()
@telemetry.traced
def get_reservation(ctx: Context) -> dict:
    """Get booking dates and listing for the verified guest in this call. No arguments needed."""
    call_id=access(ctx)
    with lock:
        result=ops.reservation(call_id)
        if result.get('ok'): ops.mark_answer_pending(call_id)
    log.info('get_reservation ok=%s',result.get('ok')); return result

@server.tool()
@telemetry.traced
def get_apartment(ctx: Context) -> dict:
    """Get verified guest apartment name, city, Wi-Fi network and router location. Does not provide access codes."""
    call_id=access(ctx)
    with lock:
        result=ops.apartment(call_id)
        if result.get('ok'): ops.mark_answer_pending(call_id)
    log.info('get_apartment ok=%s',result.get('ok')); return result

@server.tool()
@telemetry.traced
def get_wifi_credentials(ctx: Context) -> dict:
    """Return the exact Wi-Fi network and password only for the reservation verified in this call. Use when the verified guest asks for their Wi-Fi credentials; never reuse the result for another caller."""
    call_id=access(ctx)
    with lock:
        result=ops.wifi_credentials(call_id)
        if result.get('ok'): ops.mark_answer_pending(call_id,'Wi-Fi details given on the guest call')
    log.info('get_wifi_credentials ok=%s',result.get('ok')); return result

@server.tool()
@telemetry.traced
def get_guest_access_instructions(ctx: Context) -> dict:
    """Return reservation-scoped primary entry instructions and eligible credentials after verification. Scheduled codes include their activation time. Never ask the guest to repeat a code aloud."""
    call_id=access(ctx)
    with lock:
        result=ops.guest_access_instructions(call_id)
        if result.get('ok'): ops.mark_answer_pending(call_id)
    log.info('get_guest_access_instructions ok=%s',result.get('ok')); return result

@server.tool()
@telemetry.traced
def get_lock_status(ctx: Context) -> dict:
    """Return the imported smart-lock snapshot only for devices in the verified reservation's access path. It is not live; always state the returned timestamp."""
    with lock: result=ops.lock_status(access(ctx))
    log.info('get_lock_status ok=%s devices=%s',result.get('ok'),len(result.get('devices',[]))); return result

@server.tool()
@telemetry.traced
def get_backup_key(case_id: str, ctx: Context) -> dict:
    """Return a reviewed backup key-box location and code only when the verified reservation's open access playbook has reached its backup step. If unavailable, record backup_unavailable and escalate."""
    with lock: result=ops.backup_key(access(ctx),case_id)
    log.info('get_backup_key ok=%s available=%s',result.get('ok'),result.get('available')); return result

@server.tool()
@telemetry.traced
def search_knowledge(query: str, ctx: Context) -> dict:
    """Search reviewed guest-safe operational guidance within the verified guest's unit/building/property/city. A safe answer is recorded in Done today; no match opens a Guest Communication follow-up. Do not invent facts."""
    call_id=access(ctx)
    with lock:
        result=ops.search(call_id,query)
        if result.get('ok'):
            if result.get('matches'):
                result['case_record']=ops.record_answered_question(call_id)
            else:
                result['handoff']=ops.handoff_question(call_id)
    log.info('search_knowledge matches=%s case=%s',len(result.get('matches',[])),
             ((result.get('case_record') or result.get('handoff') or {}).get('case') or {}).get('id')); return result

@server.tool()
@telemetry.traced
def handoff_guest_question(request: str, ctx: Context) -> dict:
    """Open a normal-priority Guest Communication ticket when a verified request has no reviewed playbook or requires a human action, such as changing a booking or deciding compensation. Never use it before verification. request: what the guest wants, in under ten words, as a colleague would title it, e.g. 'Money back for a day without hot water'. No codes or passwords."""
    with lock: result=ops.handoff_question(access(ctx),request)
    log.info('handoff_guest_question ok=%s created=%s',result.get('ok'),result.get('created')); return result

@server.tool()
@telemetry.traced
def start_support_case(issue_type: str, ctx: Context) -> dict:
    """Start or resume a reviewed workflow for the verified reservation. Use exactly one canonical issue_type: wifi, heating, access, cleaning, broken_item, or noise. Follow only the returned next_step and record the caller's real outcome."""
    with lock: result=ops.start_case(access(ctx),issue_type)
    log.info('start_support_case ok=%s created=%s',result.get('ok'),result.get('created')); return result

@server.tool()
@telemetry.traced
def record_case_step(case_id: str, step_id: str, outcome: str, notes: str, ctx: Context) -> dict:
    """Record the caller's actual outcome for exactly the current support step. Use an allowed outcome returned by start_support_case or the previous step. Never infer success, skip a step, or invent notes."""
    with lock: result=ops.record_case_step(access(ctx),case_id,step_id,outcome,notes)
    log.info('record_case_step ok=%s step=%s',result.get('ok'),step_id); return result

@server.tool()
@telemetry.traced
def resolve_case(case_id: str, resolution: str, ctx: Context) -> dict:
    """Resolve an open support case only after a reviewed terminal outcome confirms the issue is resolved. State concisely what solved it or what the guest confirmed."""
    with lock: result=ops.resolve_support_case(access(ctx),case_id,resolution)
    log.info('resolve_case ok=%s changed=%s',result.get('ok'),result.get('changed')); return result

@server.tool()
@telemetry.traced
def escalate_case(case_id: str, summary: str, ctx: Context) -> dict:
    """Create or retrieve one correctly routed team ticket for an unresolved or safety-stopped workflow. Summarize only facts the guest gave and steps actually recorded."""
    with lock: result=ops.escalate_support_case(access(ctx),case_id,summary)
    log.info('escalate_case ok=%s created=%s',result.get('ok'),result.get('created')); return result

@server.tool()
@telemetry.traced
def queue_guest_update(case_id: str, update_type: str, consent_confirmed: bool, ctx: Context) -> dict:
    """Queue a demo email after a ticket exists. Ask for explicit email consent first, pass update_type ticket_created, and never say the queued email was delivered."""
    with lock: result=ops.queue_guest_update(access(ctx),case_id,update_type,consent_confirmed)
    log.info('queue_guest_update ok=%s created=%s',result.get('ok'),result.get('created')); return result

@server.tool()
@telemetry.traced
def get_case_status(case_id: str, ctx: Context) -> dict:
    """Get the verified reservation's support case, recorded events, ticket and queued guest updates. Use this to resume without repeating completed work."""
    with lock: result=ops.case_status(access(ctx),case_id)
    log.info('get_case_status ok=%s',result.get('ok')); return result

@server.tool()
@telemetry.traced
def send_guest_sms(case_id: str, message_type: str, ctx: Context) -> dict:
    """Text the verified guest what you just told them, after they agree. message_type is wifi, backup_access or ticket_summary; the server writes the text. case_id may be empty only for wifi. Say it was sent only when sent is true."""
    with lock: result=ops.send_guest_sms(access(ctx),case_id,message_type)
    log.info('send_guest_sms ok=%s type=%s code=%s',result.get('ok'),message_type,result.get('code')); return result


def timezone_name():
    return json.loads((DATA/'_meta.json').read_text()).get('timezone','Europe/Berlin')

def staff_route(path,method='GET',locked=True):
    """Register a JSON route for the local staff UI: CORS, local callers only, one lock.

    locked=False is for handlers that call Gemini or ClickHouse: they run in a worker thread and take the lock themselves.
    """
    def register(read):
        @server.custom_route(path,methods=[method,'OPTIONS'])
        async def route(request: Request):
            headers=browser_headers(request)
            if request.method=='OPTIONS':
                return Response(status_code=204,headers=headers)
            client_host=request.client.host if request.client else ''
            if client_host not in ('127.0.0.1','::1','::ffff:127.0.0.1','localhost','testclient'):
                return JSONResponse({'ok':False,'error':'Local UI access only.'},status_code=403,headers=headers)
            if foreign_origin(request.method,request.headers.get('origin','')):
                return JSONResponse({'ok':False,'error':'Cross-site request refused.'},status_code=403,headers=headers)
            body=json_object(await request.body()) if method=='POST' else None
            if method=='POST' and body is None:
                return JSONResponse({'ok':False,'error':'The body must be a JSON object.','code':'invalid_json'},status_code=400,headers=headers)
            if locked:
                with lock: result=read(request) if body is None else read(request,body)
            else: result=await asyncio.to_thread(read,request,body)
            # Keeps ClickHouse's case_events current without waiting for the phone agent's next tool call.
            if method=='POST': Thread(target=telemetry.mirror_case_events,daemon=True).start()
            status=200 if result.get('ok') else 404 if result.get('code') in ('case_not_found','task_not_found') else 400
            return JSONResponse(result,status_code=status,headers=headers)
        return route
    return register

@staff_route('/api/handled')
def handled_feed(request):
    return ops.handled_today(request.query_params.get('date'),timezone_name())

@staff_route('/api/cases')
def cases_feed(request):
    return ops.staff_cases(timezone_name())

@staff_route('/api/cases/{case_id}')
def case_feed(request):
    return ops.staff_case(request.path_params['case_id'],timezone_name())

@staff_route('/api/cases/{case_id}/copilot')
def case_copilot(request):
    # Returns at once; Gemini runs in a background thread so the shared lock is never held for seconds.
    return copilot.copilot(request.path_params['case_id'])

@staff_route('/api/chat/reservations')
def chat_reservations(request):
    return chat.reservations()

# A turn waits seconds on Gemini, which the phone agent must not queue behind; the chat locks each operation instead.
@staff_route('/api/chat',method='POST',locked=False)
def chat_turn(request,body):
    return chat.turn(body.get('reservation_id'),body.get('thread_id'),message_text(body.get('text')))

@staff_route('/api/cases/{case_id}/advance',method='POST')
def case_advance(request,body):
    return ops.advance_staff_case(request.path_params['case_id'],body.get('by'),timezone_name())

def message_text(value):
    text=str(value or '').strip()
    return text[:4000] if text else None

@staff_route('/api/board')
def board_feed(request):
    return board.board(ZoneInfo(timezone_name()))

@staff_route('/api/cases/{case_id}/tasks/{task_id}',method='POST')
def task_tick(request,body):
    return board.tick_task(request.path_params['case_id'],request.path_params['task_id'],body.get('state'),body.get('by'))

@staff_route('/api/cases/{case_id}/decisions',method='POST')
def case_decision(request,body):
    if 'decision' not in body: return {'ok':False,'error':'decision is required; send null to undo.','code':'invalid_request'}
    return board.decide(request.path_params['case_id'],body['decision'],body.get('by'))

@staff_route('/api/cases/{case_id}/messages',method='POST')
def case_message(request,body):
    case_id,text,kind=request.path_params['case_id'],message_text(body.get('text')),body.get('kind')
    if not text or kind not in KINDS: return {'ok':False,'error':'Send text and a kind of guest, auto or staff.','code':'invalid_request'}
    if board.has(case_id): return board.add_message(case_id,person(body.get('who')),kind,text,ZoneInfo(timezone_name()))
    return ops.add_case_message(case_id,person(body.get('who')),kind,text,timezone_name())

# The phone worker knows its call id, not the case id a tool call creates later; the token keeps a browser tab from speaking for a call.
@staff_route('/api/calls/{call_id}/start',method='POST')
def call_start(request,body):
    call_id=request.path_params['call_id']
    if not secrets.compare_digest(request.headers.get('authorization',''),'Bearer '+required('MCP_API_TOKEN')):
        return {'ok':False,'error':'Unauthorized voice worker.','code':'unauthorized'}
    if len(call_id)!=32 or any(c not in '0123456789abcdef' for c in call_id):
        return {'ok':False,'error':'Missing or invalid call identifier.','code':'invalid_request'}
    return voice.start(call_id)

@staff_route('/api/calls/{call_id}/turns',method='POST')
def call_turn(request,body):
    call_id=request.path_params['call_id']
    if not secrets.compare_digest(request.headers.get('authorization',''),'Bearer '+required('MCP_API_TOKEN')):
        return {'ok':False,'error':'Unauthorized voice worker.','code':'unauthorized'}
    if len(call_id)!=32 or any(c not in '0123456789abcdef' for c in call_id):
        return {'ok':False,'error':'Missing or invalid call identifier.','code':'invalid_request'}
    return voice.turn(call_id,body.get('role'),body.get('text'))

@staff_route('/api/voice/token',method='POST')
def voice_token(request,body):
    url,key,secret=(os.getenv(name,'').strip() for name in ('LIVEKIT_URL','LIVEKIT_API_KEY','LIVEKIT_API_SECRET'))
    if not (url and key and secret): return {'ok':False,'error':'Voice calls are not set up on this backend.','code':'voice_unconfigured'}
    return browser_call(ops,body.get('reservation_id'),url,key,secret,os.getenv('AGENT_NAME') or 'arbio-python-agent')

@staff_route('/api/calls/{call_id}/end',method='POST')
def call_end(request,body):
    call_id=request.path_params['call_id']
    if not secrets.compare_digest(request.headers.get('authorization',''),'Bearer '+required('MCP_API_TOKEN')):
        return {'ok':False,'error':'Unauthorized voice worker.','code':'unauthorized'}
    if len(call_id)!=32 or any(c not in '0123456789abcdef' for c in call_id):
        return {'ok':False,'error':'Missing or invalid call identifier.','code':'invalid_request'}
    return voice.end(call_id)

@staff_route('/api/cases/{case_id}/reply',method='POST')
def case_reply(request,body):
    case_id,text,by=request.path_params['case_id'],message_text(body.get('text')),person(body.get('by')) or 'Staff'
    if not text: return {'ok':False,'error':'text is required.','code':'invalid_request'}
    on_board=board.has(case_id)
    result=(board.reply(case_id,text,by,ZoneInfo(timezone_name())) if on_board
            else ops.add_case_message(case_id,by,'staff',text,timezone_name(),event_type='reply_sent'))
    if body.get('sms') is True and result.get('ok'):
        if on_board: reservation_id=next(iter(board.reservation_ids(case_id)),None)
        else: reservation_id=(ops.case_store.get_case(case_id) or {}).get('reservation_id')
        result['sms']=ops.text_guest(reservation_id,text)
    return result

@staff_route('/api/events',method='POST',locked=False)
def board_event(request,body):
    if body.get('replay')=='next': return replay.next()
    case_id,text=str(body.get('case_id') or ''),message_text(body.get('text'))
    if not case_id or not text: return {'ok':False,'error':'Send {replay:"next"} or a case_id and text.','code':'invalid_request'}
    return replay.event(case_id,text,person(body.get('who')) or None)

@staff_route('/api/replay/reset',method='POST',locked=False)
def replay_reset(request,body):
    # A second take of the demo must not resume the first take's call or chat, so the day's live cases go with the board.
    with lock:
        store.clear(); chat.threads.clear(); voice.calls.clear()
        for kept in (ops.call_cases,ops.pending_answers,ops.incidents_told): kept.clear()
    return replay.reset()

def report(traces):
    # Telemetry writes to ClickHouse; a click on the replay bar must not wait for it.
    def send():
        for trace in traces: telemetry.log_trace(**trace)
        telemetry.mirror_case_events()
    Thread(target=send,daemon=True).start()

if __name__=='__main__':
    required('MCP_API_TOKEN')
    # Read the imported metadata from disk; ingestion and MCP must use same snapshot.
    snapshot=json.loads((DATA/'_meta.json').read_text())['snapshotAt']
    client=db()
    store=CaseStore(CASE_DB)
    repo=Repository(client)
    ops=Operations(repo,snapshot,store)
    board=BoardStore(CASE_DB)
    seeded=board.seed(BOARD_SNAPSHOT,ids_resolver(repo),log)
    ops.incidents=KnownIncidents(board,repo,ZoneInfo(timezone_name()))
    log.info('Board: %s',f'seeded {seeded} cases from {BOARD_SNAPSHOT}' if seeded else 'cases already stored')
    # Own clients: the detectors run outside the lock, beside tool calls that use the shared reader.
    reader,staff=db(),db(False)
    replay=Replay(board,ZoneInfo(timezone_name()),lock,BOARD_SNAPSHOT,ids_resolver(repo),
                  lambda open_cases: run_detectors(reader,snapshot,open_cases,staff_client=staff),report=report)
    found,_=replay.seed_findings()
    log.info('Detectors: %s new findings on the board',len([c for c in found if c['rule_id'].startswith('detector.')]))
    # The copilot is staff-side and reads the staff-only tables; the phone agent keeps the reader client.
    copilot=Copilot(repo,StaffData(db(False)),board,store,ZoneInfo(timezone_name()),snapshot)
    chat=Chat(ops,lock,timezone_name())
    voice=Voice(ops,timezone_name())
    log.info('Starting MCP at http://127.0.0.1:%s/mcp (snapshot %s, cases %s)',os.getenv('MCP_PORT','8000'),snapshot,CASE_DB)
    try: server.run(transport='streamable-http')
    finally: client.close()
