import os
import tempfile

# Tests never touch the dev database or the network.
os.environ["PP_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["GATE_MODE"] = "rules_only"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["PP_ROSTER_LOCAL"] = os.path.join(tempfile.mkdtemp(), "roster_local.yaml")
# Tests say who they are with an X-User header; the app itself signs in with a password (D-038).
os.environ["AUTH_MODE"] = "header"
