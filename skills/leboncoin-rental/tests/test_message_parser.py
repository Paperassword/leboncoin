from __future__ import annotations

# pyright: reportMissingImports=false

import unittest

from src.parsers import parse_message_html


class MessageHtmlParserTests(unittest.TestCase):
    def test_parse_message_html_extracts_sender_timestamp_and_body(self) -> None:
        html = """
        <main>
          <article data-qa-id="message-content">
            <div data-qa-id="sender">Alice Martin</div>
            <time datetime="2026-03-16T09:00:00Z">Aujourd'hui</time>
            <p>Bonjour, votre appartement est-il toujours disponible ?</p>
          </article>
        </main>
        """

        parsed = parse_message_html(html)

        self.assertEqual(parsed.sender, "Alice Martin")
        self.assertEqual(parsed.timestamp, "2026-03-16T09:00:00Z")
        self.assertEqual(
            parsed.body_text,
            "Bonjour, votre appartement est-il toujours disponible ?",
        )

    def test_parse_message_html_handles_missing_sender_and_timestamp(self) -> None:
        html = """
        <main>
          <article data-qa-id="message-content">
            <p>Je peux emmenager des la semaine prochaine.</p>
          </article>
        </main>
        """

        parsed = parse_message_html(html)

        self.assertIsNone(parsed.sender)
        self.assertIsNone(parsed.timestamp)
        self.assertEqual(
            parsed.body_text, "Je peux emmenager des la semaine prochaine."
        )

    def test_parse_message_html_handles_multisection_snapshot_with_iframe_block(
        self,
    ) -> None:
        html = """
        <main><section data-qa-id="message-content"><p>Message principal.</p></section></main>
        <!-- frame:https://www.leboncoin.fr/messages/frame/1 -->
        <html>
          <body>
            <article data-qa-id="message-content">
              <div data-qa-id="sender">Camille</div>
              <time>Hier</time>
              <p>Message iframe secondaire.</p>
            </article>
          </body>
        </html>
        """

        parsed = parse_message_html(html)

        self.assertEqual(parsed.sender, "Camille")
        self.assertEqual(parsed.timestamp, "Hier")
        self.assertEqual(parsed.body_text, "Message principal.")


if __name__ == "__main__":
    unittest.main()
