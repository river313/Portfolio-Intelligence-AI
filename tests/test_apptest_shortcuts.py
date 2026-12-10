"""
tests/test_apptest_shortcuts.py — AppTest Regression Suite for AI Workspace Prompt Shortcuts

Verifies that clicking quick-prompt pills and suggested-analysis cards:
  - Safely populates `ws_question_box` before widget instantiation via `on_click` callbacks
  - Never raises `StreamlitWidgetAlreadyInstantiatedError` across repeated switches
  - Never auto-executes analyses on shortcut selection
  - Allows editing the populated prompt freely
  - Executes the intended workflow only when `Ask AI ->` (`ws_ask_btn`) is explicitly clicked
"""

from __future__ import annotations

import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from ui.pages.ai_workspace import SAMPLE_PROMPTS, SUGGESTED_CARDS

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


class TestAIWorkspacePromptShortcuts(unittest.TestCase):
    def test_all_shortcuts_populate_without_auto_executing_and_allow_editing(self) -> None:
        at = AppTest.from_file(APP_PATH, default_timeout=45).run()
        self.assertFalse(at.exception, f"Initial render raised exception: {at.exception}")

        # 1. Click every quick-prompt pill (`Try asking:`) and verify prompt population + zero execution
        for short_lbl, full_prompt in SAMPLE_PROMPTS:
            at.button(key=f"ws_pill_{short_lbl}").click().run()
            self.assertFalse(at.exception, f"Clicking pill '{short_lbl}' raised: {at.exception}")
            self.assertEqual(at.text_input(key="ws_question_box").value, full_prompt)
            self.assertIsNone(at.session_state["active_inline_workflow"])
            self.assertFalse(at.session_state["guided_portfolio_active"])
            self.assertEqual(at.session_state["assistant_history"], [])
            self.assertEqual(at.session_state["nav_section"], "AI Workspace")

        # 2. Click every suggested-analysis card (`Suggested analyses`) and verify switch overwrites cleanly
        for idx, card in enumerate(SUGGESTED_CARDS):
            at.button(key=f"ws_card_{idx}").click().run()
            self.assertFalse(at.exception, f"Clicking card '{card['title']}' raised: {at.exception}")
            self.assertEqual(at.text_input(key="ws_question_box").value, card["prompt"])
            self.assertIsNone(at.session_state["active_inline_workflow"])
            self.assertFalse(at.session_state["guided_portfolio_active"])
            self.assertEqual(at.session_state["assistant_history"], [])
            self.assertEqual(at.session_state["nav_section"], "AI Workspace")

        # 3. Switch back from a card to a pill (`Withdraw $250k`) to ensure repeated switching never errors
        first_lbl, first_prompt = SAMPLE_PROMPTS[0]
        at.button(key=f"ws_pill_{first_lbl}").click().run()
        self.assertFalse(at.exception, f"Switching back to pill '{first_lbl}' raised: {at.exception}")
        self.assertEqual(at.text_input(key="ws_question_box").value, first_prompt)
        self.assertIsNone(at.session_state["active_inline_workflow"])

        # 4. Edit the populated prompt freely without auto-executing
        edited_prompt = "What happens if I withdraw $100,000 proportionally?"
        at.text_input(key="ws_question_box").set_value(edited_prompt).run()
        self.assertFalse(at.exception)
        self.assertEqual(at.text_input(key="ws_question_box").value, edited_prompt)
        self.assertIsNone(at.session_state["active_inline_workflow"])

        # 5. Explicitly press Ask AI -> verify intended workflow launches cleanly
        at.button(key="ws_ask_btn").click().run()
        self.assertFalse(at.exception, f"Explicit Ask AI click raised: {at.exception}")
        wf = at.session_state["active_inline_workflow"]
        self.assertIsNotNone(wf)
        assert wf is not None
        self.assertEqual(wf["route"], "WITHDRAWAL_SIM")
        self.assertEqual(wf["intent"]["amount"], 100_000.0)
        self.assertEqual(wf["intent"]["funding_method"], "PROPORTIONAL")

        # 6. Select another shortcut while a workflow is active -> switches input cleanly without error or auto-reset
        at.button(key="ws_pill_Rates +100 bps").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(
            at.text_input(key="ws_question_box").value,
            "What happens if interest rates increase by 100 basis points?",
        )
        # Active workflow remains until user explicitly submits the new prompt
        self.assertEqual(at.session_state["active_inline_workflow"]["route"], "WITHDRAWAL_SIM")

        at.button(key="ws_ask_btn").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["active_inline_workflow"]["route"], "STRESS_SIM")
        self.assertEqual(at.session_state["active_inline_workflow"]["intent"]["dgs10_shift_bps"], 100)


if __name__ == "__main__":
    unittest.main()
