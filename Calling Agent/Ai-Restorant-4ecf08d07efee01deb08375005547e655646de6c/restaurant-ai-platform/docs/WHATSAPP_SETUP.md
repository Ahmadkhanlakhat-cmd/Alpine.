# Official WhatsApp setup (not enabled by default)

1. Create/configure a Meta developer app and WhatsApp Business Platform product through Meta's official tools.
2. Begin with Meta's test phone number. Do not start with the business's main phone number.
3. Review current number eligibility and official WhatsApp Business app coexistence options before changing any existing registration. Do not disconnect/migrate a number based on this starter's instructions.
4. Configure `WHATSAPP_ENABLED=true`, a random `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, and the required access token/phone-number ID in a protected secret store or local `.env` for development. Never commit secrets.
5. Meta webhook verification requires a publicly reachable HTTPS callback in a real deployment; localhost alone is not generally reachable by Meta. Use a controlled test tunnel only if you understand its security implications.
6. Subscribe to required webhook fields in Meta's dashboard. Verify signatures and map each incoming message to the correct restaurant/tenant before processing.
7. Implement official Graph API outbound sends, templates when required, rate limits, retries, and delivery status tracking. This starter intentionally does not send live messages.
8. Follow current Meta policy, customer opt-in, messaging-window and pricing requirements.
