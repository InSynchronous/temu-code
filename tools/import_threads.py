#!/usr/bin/env python3
"""Load full DM history into thread_messages for the dashboard."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import store

store.init()
print("imported from export:", store.import_exports())
print("incoming synced:", store.sync_incoming())
print("ai messages marked:", store.mark_all_ai())
print("context backfilled:", store.backfill_context())
print("context duplicates removed:", store.dedupe_context())
print("export threads merged:", store.merge_export_threads())
print("ai replies added:", store.backfill_ai_replies())
with store.conn() as db:
    print("thread messages:", db.execute("select count(*) from thread_messages").fetchone()[0])
    for row in db.execute("""
        select thread_id, count(*) as n, sum(is_me) as mine, sum(is_ai) as ai,
               min(ts) as first, max(ts) as last
        from thread_messages group by thread_id order by last desc
    """):
        print(dict(row))
