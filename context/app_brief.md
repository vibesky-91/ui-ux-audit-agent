# App brief

- App: Example Shop (a fictional shopping app, used here as the worked example; replace this brief with your own app's)
- Category: online shopping: browse products, add them to a cart, pay, and track orders
- Monetisation: margin on products sold; free delivery above a minimum order value; an optional paid membership with faster delivery
- Primary user for this review: a shopper who wants to find a product, check its price and delivery, and pay with confidence

## Journeys

1. Sign-up and onboarding: first launch -> phone or email sign-in -> one-time code -> home. Goal: get from install to a home screen ready to shop.
2. Discover: home, categories and search -> search results or a category listing. Goal: find products worth a closer look.
3. Product page: a product's page -> price, delivery, options and reviews -> add to cart. Goal: understand the product and decide.
4. Cart and checkout: cart -> delivery address -> delivery option -> order summary. Goal: review what will be bought and what it costs.
5. Pay: payment method chosen -> payment app or gateway -> payment result (success or failure) -> order confirmation. Goal: pay and know the order went through.
6. Orders and account: orders list, order detail and tracking, profile, saved addresses and payment methods, membership. Goal: see and manage orders and the account.
7. Log out: account -> settings -> log out -> confirmation -> signed-out screen. Goal: sign out cleanly and know it worked.

## Product rules (from the product owner)

- P-01: The delivery fee and any membership discount shown in the cart must match the order summary and the payment screen.
- P-02: Free delivery applies to orders above $50; below it, the cart says how much more is needed.

## Scope rules

- Off-limits: account deletion.
- Payments can be real purchases. Third-party payment screens (an app-store sheet, a payment app, a payment gateway page) are not the app's UI: not reviewed. In scope: how the app hands over to them and what it shows after (payment result, order confirmation).
- Personal data (phone number, names, one-time codes, payment IDs, emails, addresses) is masked on every screen; masked areas are not UI.
- Reviewers at the company know every screen, so precision beats recall.

The capture notes for each run (accounts, what the recordings show) are added below this brief when the review runs.
