import json
import logging
import os
import secrets
import telemetry
from threading import RLock
from mcp.server.fastmcp import FastMCP, Context
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from case_store import CaseStore
from config import CASE_DB, DATA, db, required
from operations import Operations
from repository import Repository

logging.basicConfig(level=logging.INFO)
log=logging.getLogger('arbio-mcp')
server=FastMCP('Arbio Guest Operations',host='127.0.0.1',port=int(os.getenv('MCP_PORT','8000')),stateless_http=True,json_response=True)
ops=None
lock=RLock()


def browser_headers(request):
    origin=request.headers.get('origin','')
    allowed={value.strip() for value in os.getenv(
        'ARBIO_UI_ORIGINS','http://127.0.0.1:5173,http://localhost:5173'
    ).split(',') if value.strip()}
    headers={'Cache-Control':'no-store'}
    if origin in allowed:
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
    with lock: result=ops.reservation(access(ctx))
    log.info('get_reservation ok=%s',result.get('ok')); return result

@server.tool()
@telemetry.traced
def get_apartment(ctx: Context) -> dict:
    """Get verified guest apartment name, city, Wi-Fi network and router location. Does not provide access codes."""
    with lock: result=ops.apartment(access(ctx))
    log.info('get_apartment ok=%s',result.get('ok')); return result

@server.tool()
@telemetry.traced
def get_wifi_credentials(ctx: Context) -> dict:
    """Return the exact Wi-Fi network and password only for the reservation verified in this call. Use when the verified guest asks for their Wi-Fi credentials; never reuse the result for another caller."""
    with lock: result=ops.wifi_credentials(access(ctx))
    log.info('get_wifi_credentials ok=%s',result.get('ok')); return result

@server.tool()
@telemetry.traced
def get_guest_access_instructions(ctx: Context) -> dict:
    """Return reservation-scoped primary entry instructions and eligible credentials after verification. Scheduled codes include their activation time. Never ask the guest to repeat a code aloud."""
    with lock: result=ops.guest_access_instructions(access(ctx))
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
    """Search reviewed guest-safe operational guidance within the verified guest's unit/building/property/city. Guidance may be incomplete; do not invent facts."""
    with lock: result=ops.search(access(ctx),query)
    log.info('search_knowledge matches=%s',len(result.get('matches',[]))); return result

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


def timezone_name():
    return json.loads((DATA/'_meta.json').read_text()).get('timezone','Europe/Berlin')

def staff_route(path,method='GET'):
    """Register a JSON route for the local staff UI: CORS, local callers only, one lock."""
    def register(read):
        @server.custom_route(path,methods=[method,'OPTIONS'])
        async def route(request: Request):
            headers=browser_headers(request)
            if request.method=='OPTIONS':
                return Response(status_code=204,headers=headers)
            client_host=request.client.host if request.client else ''
            if client_host not in ('127.0.0.1','::1','::ffff:127.0.0.1','localhost','testclient'):
                return JSONResponse({'ok':False,'error':'Local UI access only.'},status_code=403,headers=headers)
            body=await request.json() if method=='POST' else None
            with lock: result=read(request) if body is None else read(request,body)
            status=200 if result.get('ok') else 404 if result.get('code')=='case_not_found' else 400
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

@staff_route('/api/cases/{case_id}/advance',method='POST')
def case_advance(request,body):
    return ops.advance_staff_case(request.path_params['case_id'],body.get('by'),timezone_name())

if __name__=='__main__':
    required('MCP_API_TOKEN')
    # Read the imported metadata from disk; ingestion and MCP must use same snapshot.
    snapshot=json.loads((DATA/'_meta.json').read_text())['snapshotAt']
    client=db()
    store=CaseStore(CASE_DB)
    ops=Operations(Repository(client),snapshot,store)
    log.info('Starting MCP at http://127.0.0.1:%s/mcp (snapshot %s, cases %s)',os.getenv('MCP_PORT','8000'),snapshot,CASE_DB)
    try: server.run(transport='streamable-http')
    finally: client.close()
