import json
import logging
import os
import secrets
from threading import RLock
from mcp.server.fastmcp import FastMCP, Context
from api.backend.config import DATA, db, required
from api.backend.operations import Operations
from api.backend.repository import Repository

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

if __name__=='__main__':
    required('MCP_API_TOKEN')
    # Read the imported metadata from disk; ingestion and MCP must use same snapshot.
    snapshot=json.loads((DATA/'_meta.json').read_text())['snapshotAt']
    client=db()
    ops=Operations(Repository(client),snapshot)
    log.info('Starting MCP at http://127.0.0.1:%s/mcp (snapshot %s)',os.getenv('MCP_PORT','8000'),snapshot)
    try: server.run(transport='streamable-http')
    finally: client.close()
