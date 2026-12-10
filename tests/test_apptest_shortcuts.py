"""
tests/test_apptest_shortcuts.py — AppTest Regression Suite for Welcome Gate & State A/B Shortcuts

Verifies that:
  - A fresh session starts on the minimalist Dumont Welcome screen with sidebar hidden
  - Clicking `Next ->` enters AI Workspace State A and stays dismissed across reruns
  - Clicking `Home` returns cleanly to the Welcome screen without mutating active portfolio
  - Clicking every quick-prompt pill and suggested-analysis card in State A populates
    `ws_question_box` safely via pre-widget `on_click` callbacks without auto-executing
  - Switching between shortcuts never triggers `StreamlitWidgetAlreadyInstantiatedError`
  - Editing the populated prompt and pressing `Ask AI ->` transitions cleanly to State B
"""

from __future__ import annotations

import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from ui.pages.ai_workspace import SAMPLE_PROMPTS, SUGGESTED_CARDS

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


class TestAIWorkspacePromptShortcuts(unittest.TestCase):
    def test_welcome_gate_and_all_shortcuts_populate_without_auto_executing(self) -> None:
        at = AppTest.from_file(APP_PATH, default_timeout=45).run()
        self.assertFalse(at.exception, f"Welcome render raised exception: {at.exception}")
        self.assertTrue(at.session_state["show_welcome"])
        # Sidebar nav should not be active on welcome page
        self.assertEqual(len(at.sidebar.button), 0)

        # Enter AI Workspace via centered Next -> button
        at.button(key="welcome_next_btn").click().run()
        self.assertFalse(at.exception)
        self.assertFalse(at.session_state["show_welcome"])
        self.assertEqual(at.session_state["nav_section"], "AI Workspace")
        self.assertEqual(len(at.session_state["chat_messages"]), 0)

        # Verify Home button returns to Welcome screen cleanly, then re-enter
        at.sidebar.button(key="nav_home_btn").click().run()
        self.assertFalse(at.exception)
        self.assertTrue(at.session_state["show_welcome"])
        at.button(key="welcome_next_btn").click().run()
        self.assertFalse(at.session_state["show_welcome"])

        # 1. Click every quick-prompt pill (`Try asking:`) and verify population + zero auto-execution
        for short_lbl, full_prompt in SAMPLE_PROMPTS:
            at.button(key=f"ws_pill_{short_lbl}").click().run()
            self.assertFalse(at.exception, f"Clicking pill '{short_lbl}' raised: {at.exception}")
            self.assertEqual(at.text_input(key="ws_question_box").value, full_prompt)
            self.assertEqual(len(at.session_state["chat_messages"]), 0)
            self.assertFalse(at.session_state["show_welcome"])
            self.assertEqual(at.session_state["nav_section"], "AI Workspace")

        # 2. Click every suggested-analysis card and verify overwrite cleanly without execution
        for idx, card in enumerate(SUGGESTED_CARDS):
            at.button(key=f"ws_card_{idx}").click().run()
            self.assertFalse(at.exception, f"Clicking card '{card['title']}' raised: {at.exception}")
            self.assertEqual(at.text_input(key="ws_question_box").value, card["prompt"])
            self.assertEqual(len(at.session_state["chat_messages"]), 0)

        # 3. Switch back from a card to a pill (`Withdraw $250k`)
        first_lbl, first_prompt = SAMPLE_PROMPTS[0]
        at.button(key=f"ws_pill_{first_lbl}").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.text_input(key="ws_question_box").value, first_prompt)
        self.assertEqual(len(at.session_state["chat_messages"]), 0)

        # 4. Edit populated prompt freely without executing
        edited_prompt = "What happens if I withdraw $100,000 proportionally?"
        at.text_input(key="ws_question_box").set_value(edited_prompt).run()
        self.assertFalse(at.exception)
        self.assertEqual(at.text_input(key="ws_question_box").value, edited_prompt)
        self.assertEqual(len(at.session_state["chat_messages"]), 0)

        # 5. Explicitly click Ask AI -> -> transitions to State B and runs WITHDRAWAL_SIM directly
        at.button(key="ws_ask_btn").click().run()
        self.assertFalse(at.exception, f"Ask AI transition raised: {at.exception}")
        self.assertFalse(at.session_state["show_welcome"])
        self.assertEqual(len(at.session_state["chat_messages"]), 1)
        turn = at.session_state["chat_messages"][0]["turn"]
        self.assertEqual(turn["route"], "WITHDRAWAL_SIM")
        self.assertEqual(turn["raw_artifacts"]["cashflow_impact"].requested_amount_usd, 100_000.0)
        self.assertEqual(turn["raw_artifacts"]["cashflow_impact"].funding_method, "PROPORTIONAL")
        # Suggested-analysis cards are removed in State B conversation view
        with self.assertRaises(KeyError):
            _ = at.button(key="ws_card_0")


if __name__ == "__main__":
    unittest.main()
