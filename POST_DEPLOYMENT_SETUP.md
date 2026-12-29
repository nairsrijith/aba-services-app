# Post-Deployment Setup and Administration Guide

Use this guide to deploy or update the app, complete its initial configuration, and onboard staff and clients. The application-specific workflow below is ordered to satisfy the app's prerequisites.

## Deployment and startup

Run Docker Compose commands from the directory containing `docker-compose.yml`.

### Check deployment configuration

- Confirm Docker Engine and the Docker Compose plugin are installed.
- Confirm `.env` exists and has the database credentials and a unique `SECRET_KEY` for this environment. Keep the file private.
- Review the host port mapping in `docker-compose.yml`. The provided mapping serves the app on port `8082` and PostgreSQL on `127.0.0.1`; use your configured port if it differs.
- If using the configured logo bind mount, confirm `assets/logo.png` is an image file at the host path.
- For a public deployment, put the app behind an HTTPS reverse proxy and firewall off direct access to the app port. Do not expose PostgreSQL publicly.

### Start or update the services

For an update, back up the database and uploaded files before proceeding. Pull the intended release or branch, then rebuild and start the services:

```bash
docker compose up -d --build
```

The app container waits for PostgreSQL, checks the database schema, applies pending migrations when needed, and runs initialization. On a first deployment, initialization creates the required base data and initial super-admin account. The startup process then configures invoice reminders and starts the web app. Keep the database and uploaded files in persistent storage across deployments.

Check service status and startup logs:

```bash
docker compose ps
docker compose logs --tail=100 aba_app
```

Look for successful initialization or migration messages, followed by the Flask app starting. Resolve startup errors before proceeding.

### Open the sign-in page

With the default Compose port mapping, open `http://<server-host>:8082` on a private network during setup. In production, use the HTTPS address configured on the reverse proxy.

![Application sign-in page after deployment](docs/images/post-deployment-login.png)

The screenshot shows the public sign-in page only. Sign in with an authorized account to continue setup.

## Application setup sequence

### 1. Secure the initial super-admin account

The initial deployment creates the bootstrap super-admin account:

- Email: `admin@example.com`
- Temporary password: `Admin1!` (case-sensitive)

Enter these credentials on the sign-in page. The first successful password entry requires you to set up two-factor authentication before the app completes sign-in:

1. Install or open an authenticator app on a device you control.
2. Scan the QR code, or enter the displayed secret into the authenticator app manually.
3. Enter the current six-digit code and provide the authenticator app and device names.
4. Keep the authenticator available for future sign-ins. If you lose access to it, ask an administrator to reset your 2FA.

After 2FA setup finishes, open **My Profile** and change the temporary password. Enter the current password, a new password, and its confirmation. Changing the password signs you out; sign in again with the new password and the authenticator code.

Do not use the bootstrap password for other accounts. If the bootstrap account's password has already been changed, sign in with its current password; initialization does not reset an existing admin password.
No 2FA QR code, secret, recovery code, or password is shown in the screenshots.

### 2. Configure organization settings

Before creating employee or client records, open **Organization** in the sidebar and save:

- Organization name, address, phone, email, and payment email
- Organization logo
- Gmail OAuth settings, default CC, email testing mode, and testing address
- Invoice reminder enablement, timing, repeat interval, and time of day

Keep email testing mode enabled while validating the deployment. Confirm the testing address and sender configuration before allowing real mail. Enable reminders only after email delivery and reminder timing have been reviewed.

For the local documentation walkthrough, the organization details and logo below are intentionally fictional. Email testing mode is enabled and routes messages to `test@example.com`; `example.com` is reserved for examples and is not a real test inbox. Replace it with an inbox you control before testing delivery. Gmail OAuth is not configured and invoice reminders remain disabled in this demo.

![Organization settings with fictional demo details and the sample logo](docs/images/post-deployment-organization.png)

### 3. Add designations, activities, and a mileage rate

Open **Designations** and **Activities** under administration. Add any organization-specific values before creating employee records or entering sessions:

- Designations describe an employee's job position. Common positions already seeded by initialization include Administrator, Behaviour Analyst, Senior Therapist, and Therapist.
- Activities must be assigned to the **Therapy** or **Supervision** category. The category determines which session types are available for the selected employee.
- Add at least one mileage rate with an effective date before entering mileage. A mileage entry uses the latest rate effective on or before that entry's date. If no rate applies, the entry cannot be saved.

Avoid changing or removing designations and activities after they have been used in operational records.

The standard designations and activities shown here are seeded during initialization, so no additional values were needed for this walkthrough.

![Standard employee designations](docs/images/post-deployment-designations.png)

![Standard activities and their categories](docs/images/post-deployment-activities.png)

For the local walkthrough, the illustrative rate is CAD $0.70/km effective 2026-12-28. This is demo data only; replace it with the organization's approved rate before production use.

![Configured illustrative mileage rate](docs/images/post-deployment-mileage-rate.png)

### 4. Add employees and activate their accounts

Open **Employees** and add the initial staff. Enter the designation, contact information, and required base pay. An employee with the **Behaviour Analyst** designation also needs an RBA number.

Saving an employee automatically creates their initial base pay rate using the value entered in the employee form. The employee record is active, but sign-in remains disabled until account registration is completed.

At least one active Behaviour Analyst must exist before a client can be added. The client form requires an active Analyst to be assigned.

To give an employee app access, open **Users**, choose **Send Activation Email** for that employee, and have them complete registration with the activation key and their work email. If email is not configured, an administrator can provide the activation key shown in Users. The employee sets their own password during registration and must complete the 2FA flow on first sign-in.

Treat activation keys as credentials: share them only with the intended employee through a secure channel, and never include them in documentation or screenshots. No activation email was sent during this local walkthrough.

The local walkthrough uses fictional employee records: Alex Demo (Behaviour Analyst, CAD $40/hour) and Taylor Demo (Therapist, CAD $25/hour). The email addresses use the reserved `example.com` domain, and the sample pay rates are not production compensation settings.

![Fictional employee records used in the walkthrough](docs/images/post-deployment-employees.png)

The app maps employee position to the standard account role when the employee record is created:

| Employee designation | App role |
| --- | --- |
| Administrator | Admin |
| Behaviour Analyst | Supervisor |
| Therapist or Senior Therapist | Therapist |

The super-admin account is the initial system administrator and is separate from ordinary employee records. Other custom designations default to the Therapist role; check the role in **Users** and adjust it if the position needs different access.

### 5. Add client records

Once an active Behaviour Analyst exists, open **Clients** and add each client. Enter the client's contact and address details, parent/guardian contact information, assigned Analyst, and therapy and supervision billing rates.

The assigned Analyst is the employee's **Behaviour Analyst** record. Reassign a client's Analyst before deactivating that employee.

For the walkthrough, the fictional client is Jordan Example, assigned to Alex Demo. The sample therapy and supervision billing rates are CAD $75/hour and CAD $100/hour; both are illustrative and must be replaced with actual contract rates before production use.

![Fictional client record with its assigned Analyst](docs/images/post-deployment-client.png)

### 6. Add optional client-specific pay rates

Every employee already has a base pay rate created when their employee record is saved. If compensation varies by client, open **Pay Rates** and add an employee/client-specific rate with its effective date.

When a paystub is previewed, the app uses the most recent applicable client-specific rate for a session. If none applies, it uses the employee's base rate. This step is optional and depends on the organization's compensation policy.

To demonstrate the override, the local walkthrough has a fictional CAD $30/hour rate for Taylor Demo and Jordan Example, effective 2026-12-28; Taylor's base rate remains CAD $25/hour. These rates are illustrative only.

![Base and client-specific demo pay rates](docs/images/post-deployment-pay-rates.png)

### 7. Manage employee access before entering sessions

Use **Employees** for employment status and **Users** for account access:

- **Deactivate/reactivate:** Deactivation disables sign-in and clears the employee's password. An employee supervising active clients cannot be deactivated until those clients are reassigned. Reactivation prepares a new activation key; the employee must register again.
- **Activate sign-in:** Newly added and reactivated employees cannot sign in until they complete registration with an activation key.
- **Manual lock/unlock:** In **Users**, an administrator can lock an account until an administrator explicitly unlocks it. This is separate from deactivating an employee.
- **Automatic lockout:** For non-super accounts, repeated incorrect passwords trigger a timed lockout (15 minutes after the third failure, increasing with further failures). It unlocks when the timer expires, or an administrator can unlock it sooner from **Users**. The super-admin account is exempt from automatic lockout.
- **2FA reset:** An administrator can reset an employee's 2FA from **Users**. The employee must enroll again on their next sign-in.
- **Admin role:** An administrator can promote an eligible user to Admin or demote them back to the role associated with their designation. Give Admin access only to staff who need administrative permissions.

![User roles and access state; activation keys are redacted](docs/images/post-deployment-user-management.png)

### 8. Understand role-based access

“Analyst” in this workflow means an employee whose designation is **Behaviour Analyst**; the corresponding app role is named **Supervisor**.

| Capability | Admin / Super Admin | Analyst (Supervisor role) | Therapist |
| --- | --- | --- | --- |
| Employees, clients, designations, activities | Manage | No admin screens | No admin screens |
| Organization settings, user management, rates, invoices | Manage | No access | No access |
| Sessions | View and record across active clients and eligible staff | View sessions for supervised clients; record for supervised clients and eligible staff | View own sessions; record for self, using Therapy activities |
| Mileage | View and record across active clients and eligible staff | View and record mileage for supervised clients | View own mileage and record for self |
| Paystubs | View and generate for employees | View own paystubs | View own paystubs |

Administrators can create sessions for active non-administrator staff. Analysts can choose their own employee record or eligible active therapists/senior therapists, but only clients assigned to them. Therapists record sessions under their own employee record. Available activity categories follow the selected employee's designation: Behaviour Analysts can use Therapy or Supervision activities; therapists can use Therapy activities.

### 9. Enter sessions and mileage

After staff, clients, activities, and mileage rates are ready:

1. Use **Session** to record sessions. Select the client, eligible employee, date, times, and activity. The app calculates session duration and validates that the activity category is allowed for the selected employee.
2. Use **Mileage** to enter a date, distance, client, employee, and optional description. The effective mileage rate for that date is used to calculate the amount.
3. Admins can work across active clients and eligible staff. Analysts are scoped to clients they supervise and can select themselves or eligible therapists. Therapists can enter only their own sessions and mileage.
4. Review the role-specific lists after saving: administrators see organization records, Analysts see supervised-client records, and Therapists see their own records.

For the walkthrough, the Admin account entered a 1.5-hour Therapy session for Taylor Demo, a 1-hour Supervision session for Alex Demo, and 12.5 km of travel for Taylor Demo. At the demo mileage rate, the travel cost is CAD $8.75. These records and the rates used are fictional.

![Demo sessions entered by the Admin](docs/images/post-deployment-sessions.png)

![Session entry form with fictional demo records](docs/images/post-deployment-session-entry.png)

![Demo mileage entry and calculated cost](docs/images/post-deployment-mileage-entry.png)

### 10. Generate invoices and paystubs

- **Invoices:** Admins and Super Admins open **Invoices**, select a client and date range, review eligible uninvoiced sessions and mileage, choose the items to include, and save the invoice. The saved invoice starts as a Draft. From its actions, choose **Mark as Sent** to generate and email it; after a payment is received, choose **Record Payment** and enter the amount and payment details. Employees do not have invoice-management access.
- **Paystubs:** Admins and Super Admins open **Pay Stubs** and create a paystub by selecting an employee and pay period. Review the preview and any missing-rate warnings before saving. Paystubs include eligible sessions and unpaid mileage. Employees and Analysts can view their own paystubs, but cannot create or view other employees' paystubs.

In the walkthrough, the Admin selected two sessions and a mileage entry and created invoice `INV2026120001` for CAD $221.25. **Mark as Sent** changed it from Draft to Sent and the app reported the email was sent in testing mode to `test@example.com`. That reserved example address is not a real inbox, so this demonstrates the app's send/status flow, not receipt by a mailbox. The PDF download works; the browser opens the operating system's Save dialog, which varies by browser and OS and is not included in the app screenshots.

The Admin then recorded a full fictional payment of CAD $221.25 dated 2026-12-28, using transaction reference `DEMO-ETRANSFER-001` and the comment “Fictional demo payment; no real funds transferred.” The invoice now shows Paid with a zero balance. This is a demo record only; no real funds were received. The two example paystubs are CAD $53.75 for Taylor Demo (client-specific rate plus mileage) and CAD $40.00 for Alex Demo. These amounts are based only on the fictional demo rates; the paystubs were not emailed.

![Selected invoice lines and calculated total](docs/images/post-deployment-invoice-preview.png)

![Invoice marked as sent under email testing mode](docs/images/post-deployment-invoice-sent.png)

![Record Payment form with fictional demo payment details](docs/images/post-deployment-invoice-payment-form.png)

![Invoice list showing the paid amount](docs/images/post-deployment-invoice-paid.png)

![Paid invoice detail and payment history](docs/images/post-deployment-invoice-paid-detail.png)

![Paystub preview with session and mileage totals](docs/images/post-deployment-paystub-preview.png)

![Generated fictional paystubs](docs/images/post-deployment-paystubs.png)

### 11. User profile and self-service

Each user can open **My Profile** to:

- Change their phone number and address
- Upload or update their profile picture
- Choose a theme and color scheme
- Change their password by entering the current password
- Set up or update their own 2FA

The profile displays first name, last name, email, and designation as read-only. Users cannot change these fields, their account role, employee status, or pay rates themselves. An administrator must update employment details from **Employees** and account access from **Users**. A password change signs the user out.

### 12. Final checks and ongoing care

- Confirm the admin password has been changed and 2FA works by signing in again.
- Confirm organization details, logo, and email testing configuration.
- Verify that the Analyst is active and assigned before entering clients.
- Confirm current mileage rates and employee base pay rates before entering billable activity.
- Review logs with `docker compose logs --tail=100 aba_app` and keep regular, access-controlled database and upload backups.
- Use synthetic data for smoke tests; do not enter real client information just to test the deployment.

## Troubleshooting

- **The app container exits or restarts:** inspect `docker compose logs --tail=200 aba_app`. Startup logs include database readiness, migrations, initialization, and Flask startup.
- **The app cannot reach PostgreSQL:** confirm the database container is healthy and `.env` database settings match between the services.
- **The app is not reachable at the expected URL:** check `docker compose ps`, the host port mapping, firewall rules, and reverse-proxy configuration.
- **A migration fails:** preserve the database and logs, resolve the reported migration issue, and take a fresh backup before retrying. Do not remove the persistent database volume while troubleshooting.
