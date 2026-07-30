from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AutomationTests(unittest.TestCase):
    def test_scheduled_workflow_uses_cli_not_streamlit(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "batch.yml").read_text(encoding="utf-8")
        self.assertIn('cron: "17 8,20 * * *"', workflow)
        self.assertIn('timezone: "Asia/Ho_Chi_Minh"', workflow)
        self.assertIn("python run.py --all --pipeline full", workflow)
        self.assertIn(
            "CONTENT_AGENT_PUBLISH_MODE: ${{ vars.CONTENT_AGENT_PUBLISH_MODE || 'dry-run' }}", workflow
        )
        self.assertIn("--publish-mode", workflow)
        self.assertIn("secrets.THREADS_RESPONSIBLE_AI_TOKEN", workflow)
        self.assertIn("secrets.X_STARTUP_GROWTH_TOKEN", workflow)
        self.assertIn("secrets.X_STARTUP_GROWTH_TOKEN_REFRESH_TOKEN", workflow)
        self.assertIn("secrets.X_CLIENT_SECRET", workflow)
        self.assertNotIn("streamlit run", workflow)

    def test_scheduled_workflow_retains_sqlite_handoff(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "batch.yml").read_text(encoding="utf-8")
        self.assertIn("Restore the latest SQLite snapshot", workflow)
        self.assertIn("name: content-agent-latest", workflow)
        self.assertIn("artifacts/content_agent.sqlite3", workflow)

    def test_scheduled_workflow_persists_rotated_x_token_state(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "batch.yml").read_text(encoding="utf-8")
        self.assertIn("CONTENT_AGENT_X_TOKEN_STORE: artifacts/x_tokens.enc", workflow)
        self.assertIn("secrets.CONTENT_AGENT_TOKEN_ENCRYPTION_KEY", workflow)
        self.assertIn('cp "$restore_dir/x_tokens.enc" artifacts/x_tokens.enc', workflow)
        self.assertIn("artifacts/x_tokens.enc", workflow)


if __name__ == "__main__":
    unittest.main()
