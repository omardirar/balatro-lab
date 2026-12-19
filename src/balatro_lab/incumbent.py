"""Select or withdraw a versioned universal development incumbent."""

import argparse
import json

from . import records, store


def selected(objective):
    with store.read() as conn:
        row = conn.execute(
            """select j.id, p.payload from jobs j
            join events r on r.job=j.id and r.kind='results'
            join events p on p.job=j.id and p.kind='protocol'
            where j.status='done' and json_extract(j.spec,'$.kind')!='prototype' and json_extract(j.spec,'$.universal')=1
              and json_extract(j.spec,'$.objective')=?
              and json_extract(r.payload,'$.retain')=1
              and json_extract(r.payload,'$.transfer.passed')=1 and """
            + records.DEVELOPMENT
            + """ and not exists (select 1 from events e where e.job=j.id and e.kind='withdrawn')
            order by r.id desc limit 1""",
            (objective,),
        ).fetchone()
    if row:
        protocol = json.loads(row["payload"])
        return {
            "job": row["id"],
            "program": protocol["candidate"],
            "model": protocol["model"],
        }
    return {}


def withdraw(job):
    with store.db() as conn:
        eligible = conn.execute(
            """select 1 from jobs j join events e on e.job=j.id and e.kind='results'
            where j.id=? and j.status='done' and json_extract(e.payload,'$.split')='development'
            and json_extract(e.payload,'$.retain')=1
            and json_extract(e.payload,'$.transfer.passed')=1""",
            (job,),
        ).fetchone()
        if not eligible:
            raise ValueError("No eligible universal development version")
        if not conn.execute(
            "select 1 from events where job=? and kind='withdrawn'", (job,)
        ).fetchone():
            store.record(conn, job, "withdrawn", {"reason": "operator withdrawal"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=int, help="Development incumbent to withdraw")
    withdraw(parser.parse_args().job)
