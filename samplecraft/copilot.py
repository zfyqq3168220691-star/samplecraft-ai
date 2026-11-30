"""Read-only tool contracts for the future Assistant/Copilot. No model runtime."""
from . import access,identity
from .core import WorkflowError

TOOLS={'read_issue':('issue','/api/issues/{}'),'read_task':('task','/api/tasks/{}'),
       'read_batch':('batch','/api/iterations/{}'),'read_document':('document','/api/documents/{}')}


def authorize_tool(conn,server_actor,name,arguments):
    if name not in TOOLS or not isinstance(arguments,dict) or set(arguments)!={'resource_id'}:
        raise WorkflowError('工具或参数不在允许范围内')
    kind,route=TOOLS[name]; key=arguments['resource_id']
    access.require(conn,server_actor,kind,key,'summarize')
    identity.audit(conn,server_actor,None,'tool.authorize',key,{'tool':name})
    return {'method':'GET','path':route.format(key),'actor':server_actor,'requires_live_reauthorization':True}
