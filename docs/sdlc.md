# How changes are made (summary for P1)

The full SOPs are written in phase P0 of Ardva's quality system; this is the
working summary the team follows until they are approved.

1. **Ticket.** Every change starts from a ticket that states the requirement,
   the risk class (high, medium, low for patient safety, product quality and
   data integrity) and the tests that will show it works.
2. **Branch and review.** Work on a branch; a pull request needs one reviewer
   for low risk and two, one of them the GMP expert or validation lead, for high
   risk (anything touching the audit trail, signatures, access or records).
3. **CI must pass.** Database tests, backend tests with both database drivers,
   the API tests, the type checks, the frontend build and browser test, the
   dependency audit and the container builds.
4. **Database changes** are new numbered files in `db/sql` with an Alembic
   revision that runs them. Files already released are never edited. Each new
   rule gets a check in `db/tests`.
5. **Release.** A release tag builds the images once; the same images go to
   test, then validation, then production. Release builds add a software bill
   of materials and a signature to each image. Release notes list the impact on
   validated functions for clients.
6. **Traceability.** `docs/validation/traceability.md` is updated in the same
   pull request as the requirement it covers.
