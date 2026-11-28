import json
import logging
import os
import secrets
from threading import RLock
from mcp.server.fastmcp import FastMCP, Context
from case_store import CaseStore
from config import CASE_DB, DATA, db, required
from operations import Operations
from repository import Repository

logging.basicConfig(level=logging.INFO)
log=logging.getLogger('arbio-mcp')
server=FastMCP('Arbio Guest Operations',host='127.0.0.1',port=int(os.getenv('MCP_PORT','8000')),stateless_http=True,json_response=True)
ops=None
lock=RLock()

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
def verify_guest(booking_reference: str, last_name: str, ctx: Context) -> dict:
    """Match a confirmed, complete mock booking reference and exact surname. Never call with a partial reference, inferred surname, or guessed spelling. After a mismatch, ask the caller to spell and confirm both values before one retry. Demo only."""
    call_id=access(ctx)
    with lock: result=ops.verify(call_id,booking_reference,last_name)
    log.info('verify_guest ok=%s',result.get('ok')); return result

@server.tool()
def get_reservation(ctx: Context) -> dict:
    """Get booking dates and listing for the verified guest in this call. No arguments needed."""
    with lock: result=ops.reservation(access(ctx))
    log.info('get_reservation ok=%s',result.get('ok')); return result

@server.tool()
def get_apartment(ctx: Context) -> dict:
    """Get verified guest apartment name, city, Wi-Fi network and router location. Does not provide access codes."""
    with lock: result=ops.apartment(access(ctx))
    log.info('get_apartment ok=%s',result.get('ok')); return result

@server.tool()
def search_knowledge(query: str, ctx: Context) -> dict:
    """Search reviewed guest-safe operational guidance within the verified guest's unit/building/property/city. Guidance may be incomplete; do not invent facts."""
    with lock: result=ops.search(access(ctx),query)
    log.info('search_knowledge matches=%s',len(result.get('matches',[]))); return result

@server.tool()
def start_support_case(issue_type: str, ctx: Context) -> dict:
    """Start or resume a reviewed workflow for the verified reservation. Use exactly one canonical issue_type: wifi, heating, access, cleaning, broken_item, or noise. Follow only the returned next_step and record the caller's real outcome."""
    with lock: result=ops.start_case(access(ctx),issue_type)
    log.info('start_support_case ok=%s created=%s',result.get('ok'),result.get('created')); return result

@server.tool()
def record_case_step(case_id: str, step_id: str, outcome: str, notes: str, ctx: Context) -> dict:
    """Record the caller's actual outcome for exactly the current support step. Use an allowed outcome returned by start_support_case or the previous step. Never infer success, skip a step, or invent notes."""
    with lock: result=ops.record_case_step(access(ctx),case_id,step_id,outcome,notes)
    log.info('record_case_step ok=%s step=%s',result.get('ok'),step_id); return result

@server.tool()
def resolve_case(case_id: str, resolution: str, ctx: Context) -> dict:
    """Resolve an open support case only after a reviewed terminal outcome confirms the issue is resolved. State concisely what solved it or what the guest confirmed."""
    with lock: result=ops.resolve_support_case(access(ctx),case_id,resolution)
    log.info('resolve_case ok=%s changed=%s',result.get('ok'),result.get('changed')); return result

@server.tool()
def escalate_case(case_id: str, summary: str, ctx: Context) -> dict:
    """Create or retrieve one correctly routed team ticket for an unresolved or safety-stopped workflow. Summarize only facts the guest gave and steps actually recorded."""
    with lock: result=ops.escalate_support_case(access(ctx),case_id,summary)
    log.info('escalate_case ok=%s created=%s',result.get('ok'),result.get('created')); return result

@server.tool()
def queue_guest_update(case_id: str, update_type: str, consent_confirmed: bool, ctx: Context) -> dict:
    """Queue a demo email after a ticket exists. Ask for explicit email consent first, pass update_type ticket_created, and never say the queued email was delivered."""
    with lock: result=ops.queue_guest_update(access(ctx),case_id,update_type,consent_confirmed)
    log.info('queue_guest_update ok=%s created=%s',result.get('ok'),result.get('created')); return result

@server.tool()
def get_case_status(case_id: str, ctx: Context) -> dict:
    """Get the verified reservation's support case, recorded events, ticket and queued guest updates. Use this to resume without repeating completed work."""
    with lock: result=ops.case_status(access(ctx),case_id)
    log.info('get_case_status ok=%s',result.get('ok')); return result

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
