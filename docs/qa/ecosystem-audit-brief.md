> King's brief, saved verbatim 10 Dec 2026. Operating rules and the Phase 1 scope from his 10 Dec message: no real money, no prod data changes, no security loosening; transactional tests on STAGING only, prod browse-only; one owner per file; Phase 1 (before go/no-go) = fix #1318/#1319 CI, four Cursor area audits (APIs, DB, Auth/RBAC, Tests), Sonnet browser journeys on staging, issue triage, n8n inventory (all stay inactive); Phase 1 report 16:00 Lusaka. Report times 10:00/13:00/16:00/19:00 with Cursor % used. Phase 2 after go/no-go: board "QA Audit" + daily summary in #convergeo-dev.

> Scope clarifications: in Phase 1 the n8n audit checks configuration and execution history only (all workflows stay inactive; no live trigger tests until King approves). Phase 1 fixes are limited to the #1318/#1319 CI failures; fixing other confirmed defects (section 10 and execution step 7) starts in Phase 2 after go/no-go, except pilot blockers King approves.

# CONVERGEO — FULL ECOSYSTEM FUNCTIONALITY, INTEGRATION & QUALITY ASSURANCE AUDIT

While the existing tasks and processes are running, can we run a comprehensive, parallel functionality and integration audit using **both Cursor and Claude**, including their respective agents, sub-agents and browser capabilities?

The objective is to establish whether **every component, feature, page, link, button, interaction, API endpoint, database operation and automation across Convergeo is working correctly, efficiently and as intended.**

I don't want us to focus exclusively on visual appearance or whether pages load. I want us to establish whether everything actually works, whether the different applications communicate correctly, whether data flows reliably across the ecosystem, and whether any functionality is broken, incomplete, disconnected, redundant or underperforming.

## 1. Deploy Cursor and Claude as Parallel QA Teams

Use both Cursor and Claude to conduct independent but coordinated audits.

- **Claude:** Use Claude in Chrome to navigate and inspect the actual applications, interact with interfaces, test user journeys, identify UI/UX problems, verify functionality and document observed failures.
- **Cursor:** Use Cursor agents and sub-agents to inspect the codebase, trace components, investigate API integrations, examine backend logic, review database operations, execute tests and identify implementation defects.
- **Cross-validation:** Where possible, have one agent identify an issue and another independently verify it through the browser or codebase.
- **Coordination:** Ensure agents communicate through the existing Slack agent channels and GitHub issue board to avoid duplicated work and conflicting code changes.

Assign dedicated agents to the following areas:

1. Customer application.
2. Vendor application.
3. Admin application.
4. Backend APIs and server-side logic.
5. Database, Supabase and data integrity.
6. n8n workflows and external integrations.
7. Authentication, RBAC and permissions.
8. UI/UX, responsive design and accessibility.
9. End-to-end testing and regression testing.
10. GitHub issues, bug tracking and remediation verification.

## 2. Comprehensive Frontend Functionality Audit

Inspect every page, route and component across all three applications:

### Customer App

- Every page, navigation item, menu and dropdown.
- Every button, link, CTA and interactive component.
- Forms, inputs, validation and submission processes.
- Registration, login, authentication and account management.
- Search, filters, sorting and pagination.
- Product/service discovery and detail pages.
- Cart, checkout, payments and order management.
- Notifications, messaging and customer support.
- User profiles, settings and preferences.
- Every customer-facing transaction and workflow.

### Vendor App

- Vendor registration, onboarding and verification.
- Vendor dashboard and analytics.
- Product and service management.
- Inventory and availability management.
- Orders, bookings and fulfilment.
- Pricing, commissions, payments and settlements.
- Vendor profiles and business settings.
- Notifications and customer communications.
- Reports, analytics and performance metrics.
- Every vendor management workflow.

### Admin App

- All administrative dashboards and modules.
- Super Admin and other administrative roles.
- Finance, Product, Vendor, Analytics and Services administration.
- User and vendor management.
- Orders, transactions, refunds and settlements.
- Platform configuration and system settings.
- Reports, analytics and operational monitoring.
- Role-based access control (RBAC).
- Permissions, protected routes and restricted actions.
- Audit logs and administrative activity tracking.

**For every component and interaction, establish:**

- Does it render correctly?
- Does it respond when clicked or interacted with?
- Does it execute the correct action?
- Does it communicate with the appropriate backend service?
- Does it return the expected response?
- Does it handle loading, success, empty and error states?
- Does it persist data correctly where applicable?
- Does it work across desktop, tablet and mobile?
- Is there any dead code, placeholder functionality or misleading interface element?

Do not mark something as functional simply because it is visible or clickable. Verify its actual outcome.

## 3. Backend API and Application Integration Audit

Trace the complete communication between the Customer App, Vendor App, Admin App and backend.

Inspect:

- All API endpoints and their implementations.
- HTTP methods, request payloads and response structures.
- Authentication tokens and session management.
- API authorization and permission enforcement.
- Data validation and sanitisation.
- Error handling and response codes.
- Database reads, writes, updates and deletions.
- API rate limits, timeouts and retry mechanisms.
- Server-side business logic.
- Environment variables and configuration.
- Third-party API integrations.
- Webhooks and event processing.

Identify:

- Frontend components calling nonexistent or incorrect endpoints.
- API endpoints that exist but are not being used correctly.
- Broken or incomplete integrations.
- Incorrect payloads and response handling.
- Missing validation or error handling.
- Data inconsistencies between applications.
- Duplicate requests and unnecessary API calls.
- Performance bottlenecks and inefficient queries.
- Security vulnerabilities and unauthorized access paths.

Trace important operations from the frontend through the API to the database and back to the frontend.

## 4. Supabase and Database Integrity Audit

Inspect the entire database architecture and its connection to all three applications.

Verify:

- Tables, columns, relationships and foreign keys.
- Row Level Security (RLS) policies.
- Database functions, triggers and stored procedures.
- Authentication and user-role mappings.
- Database permissions.
- CRUD operations.
- Data consistency across applications.
- Realtime subscriptions where applicable.
- Storage buckets and file permissions.
- Migrations and schema consistency.
- Indexing and query performance.

Pay particular attention to whether the correct data is being written, retrieved, updated and displayed in the correct application.

Identify orphaned records, duplicate data, missing relationships, broken queries and inconsistent business logic.

Do not modify production data or weaken security policies during testing.

## 5. n8n Workflow and Automation Audit

Inspect every n8n workflow connected to Convergeo.

Verify:

- Whether workflows are active and executing successfully.
- Whether triggers are firing correctly.
- Whether webhooks are connected to the correct API endpoints.
- Whether incoming and outgoing payloads are correct.
- Whether data is transferred successfully between systems.
- Whether authentication and credentials are configured correctly.
- Whether conditional branches execute as expected.
- Whether failed executions are handled appropriately.
- Whether retries, timeouts and error-handling mechanisms work.
- Whether workflows produce duplicate events or transactions.
- Whether notifications and scheduled automations execute correctly.

Trace the complete lifecycle of important operations:

**Frontend → Backend API → Database → n8n → External Service → Backend → Frontend**

Identify disconnected workflows, inactive automations, broken nodes, missing triggers, incorrect mappings and processes that silently fail.

## 6. End-to-End Cross-Application Testing

Do not audit each application in isolation.

Test complete business journeys across the entire Convergeo ecosystem.

Examples:

**Customer journey**

1. Customer registers and logs in.
2. Customer discovers a product or service.
3. Customer completes an order or booking.
4. The transaction is recorded in the database.
5. The vendor receives the corresponding notification.
6. The vendor processes the order.
7. The customer receives status updates.
8. The admin can monitor the transaction.
9. Relevant analytics and reports reflect the transaction.

**Vendor journey**

1. Vendor registers.
2. Vendor completes onboarding.
3. Vendor submits verification information.
4. Admin reviews and approves the vendor.
5. Vendor gains the appropriate access.
6. Vendor publishes products or services.
7. Customer interactions appear in the vendor dashboard.
8. Financial transactions and settlements are recorded correctly.

**Admin journey**

1. Admin logs in.
2. Admin accesses permitted modules.
3. Admin performs an authorized action.
4. Changes are reflected in the relevant applications.
5. Unauthorized roles are prevented from performing restricted actions.
6. Activity is recorded in the appropriate audit logs.

Test additional workflows covering payments, refunds, cancellations, notifications, commissions, settlements and other relevant platform operations.

## 7. GitHub Issues: Tracking, Resolution and Verification

I also want a clear picture of how existing GitHub issues are being addressed.

Review the entire relevant GitHub issue backlog.

For each issue, establish:

- Is it open, closed, in progress or blocked?
- Has anyone been assigned responsibility?
- Has work actually started?
- Is there an associated branch or pull request?
- Has the proposed fix been implemented?
- Have automated tests been written and passed?
- Has the fix been independently verified?
- Has the change introduced regressions?
- Is the issue genuinely resolved or merely marked as completed?

Cross-reference GitHub issues with the problems discovered during this audit.

Create new GitHub issues for newly discovered defects, linking them to the relevant application, component, API endpoint or workflow.

Avoid creating duplicate issues. Where appropriate, update existing issues instead.

Every issue should have:

- Clear title.
- Detailed description.
- Application/module affected.
- Steps to reproduce.
- Expected behaviour.
- Actual behaviour.
- Severity and priority.
- Evidence, logs or screenshots where available.
- Suggested resolution.
- Assigned agent or responsible developer.
- Verification criteria.

Use labels such as Critical, High, Medium, Low, Bug, UI/UX, Backend, API, Database, Integration and Regression where appropriate.

## 8. Responsive Design, Performance and Accessibility

Test all three applications across:

- Desktop.
- Tablet.
- Mobile.

Inspect:

- Broken layouts and overlapping elements.
- Horizontal scrolling.
- Incorrect spacing and alignment.
- Navigation and menu responsiveness.
- Modal and dropdown behaviour.
- Form usability.
- Touch targets.
- Typography and readability.
- Image and asset loading.
- Accessibility and keyboard navigation.
- Loading speed and unnecessary rendering.
- Console errors and failed network requests.

Ensure the applications provide a consistent, reliable experience across supported devices and browsers.

## 9. Defect Classification and Prioritisation

Every discovered issue must be categorised:

| Severity    | Definition                                                                     |
| ----------- | ------------------------------------------------------------------------------ |
| Critical    | Security breach, data loss, major transaction failure or platform-wide outage. |
| High        | Core functionality broken or major business workflow blocked.                  |
| Medium      | Important feature partially dysfunctional or significant usability issue.      |
| Low         | Minor visual, interaction or non-critical functionality defect.                |
| Improvement | Optimisation, performance enhancement or missing quality-of-life feature.      |

Distinguish between:

- Confirmed defects.
- Suspected defects requiring further investigation.
- Missing or incomplete functionality.
- Performance issues.
- Security concerns.
- Suggested improvements.

Do not report assumptions as confirmed bugs.

## 10. Remediation and Continuous Verification

The objective is not simply to produce an audit report. We must establish a continuous process of identifying, tracking, fixing and verifying defects.

For each confirmed issue:

1. Document and reproduce the issue.
2. Create or update its GitHub issue.
3. Assign the appropriate agent.
4. Investigate the underlying root cause.
5. Implement the fix in the appropriate codebase.
6. Run relevant unit, integration and end-to-end tests.
7. Have an independent agent verify the fix.
8. Conduct regression testing.
9. Update the GitHub issue with evidence.
10. Close the issue only when the acceptance criteria are satisfied.

Avoid unnecessary rewrites or changes to functioning features. Preserve existing architecture, business logic and working functionality.

Do not allow multiple agents to modify the same files or modules simultaneously without coordination.

Do not deploy unverified changes to production.

## 11. Reporting and Progress Monitoring

Maintain a central QA tracking board accessible to the existing agents through Slack and GitHub.

Provide a consolidated report showing:

- Total pages and routes inspected.
- Total components and interactions tested.
- Number of tests passed and failed.
- Defects discovered by application.
- Defects grouped by severity.
- Backend/API integration status.
- Database integrity status.
- n8n workflow status.
- Existing GitHub issues and their resolution progress.
- New issues created.
- Fixes implemented.
- Fixes independently verified.
- Outstanding blockers.
- Outstanding risks.
- Overall platform readiness.

Every finding should be traceable to a specific page, component, API endpoint, database operation, workflow or GitHub issue.

## 12. Execution Instructions

Proceed with the following priorities:

1. Establish the complete application, codebase, API, database and n8n workflow inventory.
2. Start independent parallel audits using Cursor and Claude.
3. Test all three applications systematically.
4. Trace cross-application and backend integrations.
5. Review existing GitHub issues and identify unresolved defects.
6. Record and prioritise all findings.
7. Begin resolving confirmed defects in parallel where safe.
8. Independently verify fixes and conduct regression tests.
9. Maintain continuous progress updates through the existing Slack and GitHub infrastructure.

**Important considerations:**

- Do not stop at superficial visual inspection.
- Do not assume that a working frontend means the backend is functioning.
- Do not assume that an API response means the complete business operation succeeded.
- Do not assume that a workflow is functional simply because it is active.
- Do not close GitHub issues without evidence of resolution.
- Do not create duplicate work or conflicting changes between Cursor and Claude.
- Do not introduce new bugs while fixing existing ones.
- Do not compromise production data, credentials or security.

### Final Objective

I want us to reach a position where we can confidently establish that **every customer-facing, vendor-facing and administrative feature in Convergeo works as intended, all applications communicate correctly with the backend, database and n8n automations, and every identified defect is tracked through to verified resolution.**

Treat this as a comprehensive, ongoing Quality Assurance (QA), Integration Testing, Debugging and Platform Reliability initiative — not a one-time inspection.

Begin execution and report the initial findings, existing GitHub issue status, agent assignments and remediation priorities.
