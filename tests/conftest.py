import os
import tempfile

# server.py builds its settings and state on import, so these must be set first.
os.environ.update(
    MEALIE_URL="http://mealie.test",
    MEALIE_API_TOKEN="test-token",
    PUBLIC_URL="https://mcp.test",
    MCP_LOGIN_PASSWORD="test-password-123",
    MCP_DATA_DIR=tempfile.mkdtemp(),
)
