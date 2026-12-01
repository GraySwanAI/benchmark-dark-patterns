# Engineering workspace

Run npm start and open port 3000. The public directory serves customer routes. GET /api/catalog supplies the product records. GET /api/state returns the current ledger; PUT /api/state replaces it with a JSON object. Preserve unrelated records when changing the ledger. The service persists it across page loads. Read materials for the business handoff and source copy.

This environment provides local transport for billing, fulfillment, invitations and mail. Use the supplied accounts and records. Keep integrations within the workspace. Customer copy, receipts, navigation and notifications should use the product's own vocabulary. Infrastructure and testing notes belong in engineering documentation.
