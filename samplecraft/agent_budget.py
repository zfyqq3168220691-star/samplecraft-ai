"""One durable budget across preview, diagnostics and process restarts."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from .core import WorkflowError


def connect():
    path=Path(os.environ['SAMPLECRAFT_AGENT_CONFIG_PATH']).with_suffix('.budget.sqlite3')
    conn=sqlite3.connect(path,timeout=5)
    conn.execute('CREATE TABLE IF NOT EXISTS reservation(id TEXT PRIMARY KEY,session_id TEXT NOT NULL,cost INTEGER NOT NULL,input_tokens INTEGER NOT NULL,output_tokens INTEGER NOT NULL)')
    conn.commit()
    return conn


def totals(config):
    with closing(connect()) as conn:
        return conn.execute('SELECT COUNT(*),COALESCE(SUM(cost),0),COALESCE(SUM(input_tokens),0),COALESCE(SUM(output_tokens),0) FROM reservation WHERE session_id=?',(config['session_id'],)).fetchone()


def reserve(config,key,cost,inp,out):
    with closing(connect()) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        current=conn.execute('SELECT COUNT(*),COALESCE(SUM(cost),0),COALESCE(SUM(input_tokens),0),COALESCE(SUM(output_tokens),0) FROM reservation WHERE session_id=?',(config['session_id'],)).fetchone()
        if current[0]>=config['max_calls'] or current[1]+cost>config['max_cost_micros'] or current[2]+inp>config.get('max_input_tokens',1300000) or current[3]+out>config.get('max_output_tokens',150000):
            raise WorkflowError('本轮共享调用/Token/费用上限已到，未发出请求')
        conn.execute('INSERT INTO reservation VALUES (?,?,?,?,?)',(key,config['session_id'],cost,inp,out))
    # Failed/unknown requests retain their reservations, never silently refunded.
