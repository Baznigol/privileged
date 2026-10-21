import os
import tempfile

# Tests never touch the dev database or the network.
os.environ["PP_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["GATE_MODE"] = "rules_only"
os.environ["ANTHROPIC_API_KEY"] = ""
