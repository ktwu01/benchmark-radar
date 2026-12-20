# Email subscriptions with Kit

Readers subscribe on benchmark-radar.org. Each day, a GitHub workflow sends that day's brief to them through Kit. This guide tells you how to set up, run, and repair the send.

## What is where

| Item | Where |
| --- | --- |
| Kit account | Owned by the maintainer, `ktwu01`. Nobody else needs a login. |
| Signup form | Kit form `10097391`. Both forms on the site post to `https://app.kit.com/forms/10097391/subscriptions`. |
| Cadence | Custom field `frequency`, with the value `daily` or `weekly`. |
| Audiences | Kit segments named exactly `Daily` (ID `601632`, `frequency` is `daily`) and `Weekly` (ID `601633`, `frequency` is `weekly`). |
| API key | Kit V4 key "benchmark-radar send-email.yml (2026-10-26)", stored only as the GitHub secret `KIT_API_KEY`. |
| GitHub settings | Variables `KIT_DAILY_SEGMENT_ID=601632` and `KIT_WEEKLY_SEGMENT_ID=601633`. Optional variable `KIT_EMAIL_MODE`. |
| Workflow | `.github/workflows/send-email.yml`. It starts each time Deploy Dashboard finishes on `main`, and sends the daily brief once the deploy has published that day's page. On Mondays it also sends the 7-day weekly roundup to the `Weekly` segment through the same path. A catch-up run at 22:00 UTC covers a day whose deploy failed or never ran. GitHub starts the 05:00 UTC radar run hours late, so the email arrives after that late run deploys. The `email/<date>` and `email/weekly/<date>` tags keep a send from running twice. Nothing is sent before the brief is live. |
| Code | `src/benchmark_radar/email_brief.py`. It renders daily briefs and weekly roundups from committed `data/snapshots/<date>.json` files. |
| Send record | A git tag `email/<date>` for each daily brief and `email/weekly/<date>` for each weekly roundup that was sent. |

Daily subscribers receive each day's brief (`Daily` segment only). Weekly subscribers receive the Monday 7-day roundup (`Weekly` segment only): one line per day linking `/blog/<date>/`, plus the week's most-cited new benchmarks from those same snapshots (#979).

## What subscribers and the public can see

- Each subscriber receives the email. Nobody can see who else receives it.
- Kit also posts each email as a public web page on the Kit newsletter site (`ktwu01.kit.com`). The page shows the email content only. That content is already public on benchmark-radar.org.
- The subscriber list is visible only inside the Kit account.

## Set up

1. In Kit, create the segments `Daily` and `Weekly` from the `frequency` field.
2. Write down the ID of each segment. The ID is the number in the segment's URL.
3. In Kit, go to Settings → Developer and create an API key.
4. In GitHub, go to Settings → Secrets and variables → Actions.
5. Add the secret `KIT_API_KEY` with the API key.
6. Add the variable `KIT_DAILY_SEGMENT_ID` with the Daily segment ID.
7. Add the variable `KIT_WEEKLY_SEGMENT_ID` with the Weekly segment ID.

The workflow stops before it sends if a segment ID is missing, or if a segment does not have its expected name.

## Run it by hand

1. In GitHub, open Actions → Send email brief → Run workflow.
2. Type a date, or leave the date empty for today in UTC.
3. Select a cadence: `daily` for that day's brief, or `weekly` for the 7-day roundup ending on that date.
4. Select a mode:
   - `preview` renders the email and attaches it to the run as `email-<cadence>.html`. It does not touch Kit.
   - `draft` saves the email as a draft in Kit. Send or delete the draft in Kit.
   - `send` schedules the email to the matching segment 10 minutes later.
5. Open the run and read the last step.

A manual run uses `preview` by default.

## Stop all sends

1. Set the repository variable `KIT_EMAIL_MODE` to `off`.
2. To cancel an email that is already scheduled, open it in Kit within 10 minutes and unschedule it.

To start sending again, delete the variable or set it to `send`.

## When a send fails

A failed run sends a notification email to the maintainer. Read the error in the run, then do the step for that error.

- **"Brief not live":** the day's page was not published when a run checked for it (after a deploy of that day's snapshot, or at the 22:00 UTC catch-up). Check the Deploy Dashboard run. When the page is live, run the workflow by hand in `send` mode for that date.
- **"Email not sent" with a Kit error:** do these steps in this order.
  1. Open Kit → Broadcasts and look for that day's subject.
  2. If Kit has the broadcast, do nothing more. The day was sent.
  3. If Kit does not have it, delete the tag with `git push origin :refs/tags/email/<date>` (or `email/weekly/<date>` for a weekly roundup).
  4. Run the workflow by hand in `send` mode for that date and cadence.
- **"this send was recorded or is unresolved":** the tag `email/<date>` or `email/weekly/<date>` exists. Do the steps above before you delete it.

The tag goes up before the workflow calls Kit. A day can be missed, but the list never gets the same day twice. Delete a tag only after you check Kit.

## Replace the API key

1. Create a new key in Kit.
2. Replace the `KIT_API_KEY` secret in GitHub.
3. Delete the old key in Kit.
4. Run the workflow by hand in `draft` mode to confirm the new key works. Delete the draft.

## Legal basics

- Keep double opt-in on in the form settings. It records when each subscriber confirmed.
- Every email has an unsubscribe link and the postal address. Kit's account email template adds both under the brief. Keep a template that has them: Kit refuses to send a broadcast without an unsubscribe link, so a template without one makes the send fail visibly.
- The privacy notice in the site footer says what Kit stores and how to ask for deletion. Update it if the provider changes.

## History

- 2026-10-26: Kit was set up, and the first email was sent. Broadcast 26620649 went to 1 recipient at 18:49 UTC, and the tag is `email/2026-10-26`.
- 2026-10-26: Broadcast 26620303 is a test draft from the end-to-end test. Drafts never send, so it can stay.
- 2026-10-26: The first scheduled run failed with "Brief not live" while the page was live. That was a bug in the live check, fixed in #993. A failed check sends nothing, so if that error appears again, first open the page in a browser.
- 2026-10-26: The unsubscribe footer appeared twice, because the email body and Kit's template both added it. Fixed in #997. The footer now comes only from Kit's template.
