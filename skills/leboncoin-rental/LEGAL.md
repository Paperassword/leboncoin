# Legal and Compliance Notice

This project is an assistant for compliant handling of your own Leboncoin rental messages.

## Important Risk Reminder

- You must read and follow the latest Leboncoin Terms of Service and anti-automation policies.
- Any automation can create account risk, including rate limits, restrictions, suspension, or permanent bans.
- You must not use this project for spam, abusive outreach, bypass behavior, or illegal activity.
- Captcha, 2FA, and device verification are manual handoff points. No bypass behavior is supported.
- You remain responsible for account safety, legal compliance, and all outcomes.

## Explicit Acknowledgement Requirement

Before automation actions, require explicit user acknowledgement of this notice.

- First run should fail closed until acknowledgement is recorded.
- Acknowledgement state is stored locally in `data/legal-acknowledgement.json`.
- Recording acknowledgement requires an explicit `accepted=True` action in local helper flow.
- If legal terms change, bump version `LEGAL_ACK_VERSION` and require re-acknowledgement.
