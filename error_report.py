"""Safe structured exception metadata; never serialize remote messages or secrets."""
def exception_chain(exc):
    result=[];seen=set()
    while exc is not None and id(exc) not in seen and len(result)<8:
        seen.add(id(exc))
        row={'error_type':type(exc).__name__,'error_code':getattr(exc,'code',None)}
        for key in ('stage','failed_command','completed_operations'):
            value=getattr(exc,key,None)
            if value is not None:row[key]=value
        result.append(row)
        exc=exc.__cause__
    return result

def report(exc,q,version):
    return dict(format='teamspeak-forge-protocol-diagnostics/v2',app_version=version,
                error_type=type(exc).__name__,error_code=getattr(exc,'code',None),
                causes=exception_chain(exc),reads=getattr(q,'diagnostic_trace',[]) if q else [],
                writes=getattr(q,'write_trace',[]) if q else [])
