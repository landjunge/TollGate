#!/usr/bin/env python3
"""A05 prototype: roles, token auth (scrypt), separate auth store, authorized sync endpoint,
held_change release with audit, secret-leak scan, token-file mode check.
Run from repo root: PYTHONPATH=<tollgate src> python3 docs/architecture/security_prototype.py"""
import hashlib, hmac, json, os, secrets, sqlite3, stat, sys, tempfile
sys.path.insert(0, "docs/architecture")
import provider_db_prototype as A01, sync_prototype as S

PERMS = {  # role -> allowed actions (deny by default)
    "reader":   {"sync.read"},
    "operator": {"sync.read", "held.release", "held.reject", "event.ack", "update.run"},
    "admin":    {"sync.read", "held.release", "held.reject", "event.ack", "update.run", "token.manage", "adapter.register"},
}
N, R, P = 2**14, 8, 1
def _h(secret, salt): return hashlib.scrypt(secret.encode(), salt=salt, n=N, r=R, p=P, dklen=32).hex()

AUTH_DDL = """
CREATE TABLE principal(id TEXT PRIMARY KEY, role TEXT NOT NULL, salt TEXT NOT NULL, hash TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT, label TEXT);
CREATE TABLE audit(n INTEGER PRIMARY KEY, at TEXT, principal TEXT, action TEXT, allowed INTEGER, detail TEXT);
CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT,'append-only'); END;
CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT,'append-only'); END;"""

def add_principal(auth, pid, role, label=""):
    assert role in PERMS
    secret = secrets.token_urlsafe(24); salt = os.urandom(16)
    auth.execute("INSERT INTO principal VALUES(?,?,?,?,1,?,?)", (pid, role, salt.hex(), _h(secret, salt), A01.now(), label))
    auth.commit(); return f"{pid}:{secret}"          # shown once, never stored

_DUMMY = os.urandom(16)
def authenticate(auth, token):
    pid, _, sec = (token or "").partition(":")
    row = auth.execute("SELECT id,role,salt,hash,enabled FROM principal WHERE id=?", (pid,)).fetchone()
    salt = bytes.fromhex(row[2]) if row else _DUMMY            # same work for unknown ids
    ok = hmac.compare_digest(_h(sec, salt), row[3] if row else "0" * 64)
    return (row[0], row[1]) if row and ok and row[4] else None

def audit(auth, who, action, allowed, detail=""):
    auth.execute("INSERT INTO audit(at,principal,action,allowed,detail) VALUES(?,?,?,?,?)", (A01.now(), who, action, int(allowed), detail)); auth.commit()

def authorize(auth, token, action, detail=""):
    p = authenticate(auth, token)
    allowed = bool(p) and action in PERMS[p[1]]
    audit(auth, p[0] if p else "anonymous", action, allowed, detail)   # token text never logged
    if not allowed: raise PermissionError("denied")
    return p

def sync_endpoint(auth, srv, token, since, **kw):
    authorize(auth, token, "sync.read")
    return S.server_bundle(srv, since, **kw)

def release_held(auth, srv, token, held_id):
    pid, _ = authorize(auth, token, "held.release", f"held_id={held_id}")
    h = srv.execute("SELECT state FROM held_change WHERE held_id=?", (held_id,)).fetchone()
    if not h or h[0] != "held": raise ValueError("not held")
    srv.execute("UPDATE held_change SET state='applied' WHERE held_id=?", (held_id,))
    srv.execute("INSERT INTO update_event(level,kind,message,created_at) VALUES('change','held_released',?,?)", (f"released by {pid}", A01.now()))
    srv.commit()

def token_file_ok(path):                               # client-side token file: owner-only
    m = os.stat(path).st_mode
    return not (m & (stat.S_IRWXG | stat.S_IRWXO))

def scan(blob, needles): return [n for n in needles if n and n in blob]

if __name__ == "__main__":
    from tollgate.redact import redact_secrets
    ok = {}; tmp = tempfile.mkdtemp()
    srv = sqlite3.connect(":memory:"); srv.execute("PRAGMA foreign_keys=ON"); A01.load(srv)
    srv.executescript(open("src/tollgate/providerdb/sql/provider-db-v1-ops.sql").read())
    srv.execute("INSERT INTO schema_info VALUES('epoch','epoch-A')"); srv.commit()
    auth = sqlite3.connect(os.path.join(tmp, "auth.db")); auth.executescript(AUTH_DDL)
    t_read = add_principal(auth, "client-mac", "reader"); t_op = add_principal(auth, "daniel", "operator"); t_adm = add_principal(auth, "root", "admin")
    def denied(f):
        try: f(); return False
        except PermissionError: return True
    ok["1 reader may sync"] = S.client_sync(S.new_client(), lambda s, f, e, p: sync_endpoint(auth, srv, t_read, s, fetch_since=f, event_since=e, max_revs=p)) == "ok"
    ok["2 no token / wrong secret / unknown id denied"] = all(denied(lambda t=t: sync_endpoint(auth, srv, t, 0)) for t in (None, "", "client-mac:wrong", "nobody:x", t_read + "x"))
    ok["3 reader cannot release/manage"] = denied(lambda: release_held(auth, srv, t_read, 1)) and denied(lambda: authorize(auth, t_op, "token.manage"))
    srv.execute("INSERT INTO update_run(started_at,trigger,provider_id,source_id,outcome) VALUES(?,?,?,?,?)", (A01.now(), "manual", "openrouter", "x", "held"))
    srv.execute("INSERT INTO held_change(run_id,table_name,row_key,new_data,reason) VALUES(1,'price','k','{}','>+300%')"); srv.commit()
    release_held(auth, srv, t_op, 1)
    ev = srv.execute("SELECT message FROM update_event WHERE kind='held_released'").fetchone()
    ok["4 operator releases held; actor in event + audit"] = srv.execute("SELECT state FROM held_change").fetchone()[0] == "applied" and ev[0] == "released by daniel" and auth.execute("SELECT COUNT(*) FROM audit WHERE action='held.release' AND allowed=1 AND principal='daniel'").fetchone()[0] == 1
    auth.execute("UPDATE principal SET enabled=0 WHERE id='client-mac'"); auth.commit()
    ok["5 revoked token denied at once"] = denied(lambda: sync_endpoint(auth, srv, t_read, 0))
    try: auth.execute("DELETE FROM audit"); ok["6 audit append-only"] = False
    except sqlite3.DatabaseError: ok["6 audit append-only"] = True
    # leak checks
    secrets_planted = ["sk-" + secrets.token_hex(16), secrets.token_urlsafe(30)]
    os.environ["PLANT_API_KEY"] = secrets_planted[1]
    raw_err = f"401 from provider: Authorization: Bearer {secrets_planted[0]} invalid; echoed key {secrets_planted[1]}"
    clean = redact_secrets(raw_err)
    ok["7 redact strips echoed keys"] = not scan(clean, secrets_planted)
    srv.execute("INSERT INTO update_event(level,kind,message,created_at) VALUES('problem','fetch_error',?,?)", (clean, A01.now())); srv.commit()
    dump = "\n".join(srv.iterdump()); bundle = json.dumps(S.server_bundle(srv, 0))
    toks = [t_read, t_op, t_adm]; secs = [t.split(":")[1] for t in toks]
    hashes = [r[0] for r in auth.execute("SELECT hash FROM principal")]
    ok["8 tariff DB + bundle hold no keys/tokens/token hashes"] = not scan(dump + bundle, secrets_planted + secs + hashes)
    ok["9 auth store holds no plaintext secrets"] = not scan("\n".join(auth.iterdump()), secs + toks)
    neg = scan("x " + raw_err, secrets_planted)               # negative control: scanner does find unredacted keys
    ok["9b scanner sensitivity (control)"] = len(neg) == 2
    f = os.path.join(tmp, "tok"); open(f, "w").write(t_read); os.chmod(f, 0o644); bad = token_file_ok(f); os.chmod(f, 0o600)
    ok["10 token file mode check (0644 refused, 0600 ok)"] = (not bad) and token_file_ok(f)
    for k, v in ok.items(): print(("PASS " if v else "FAIL ") + k)
    sys.exit(0 if all(ok.values()) else 1)
