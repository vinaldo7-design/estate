// estate dashboard: the Inbox page (#inbox). Each category the inbox sorter
// put a message in, with a link that opens the message in Gmail.
// docs/decisions/0007-gmail-reader-and-inbox-sorter.md says why it is built
// this way: Gmail is read-only, and the sorted copy keeps no mail text, so a
// row shows its category, the rule that placed it and its link, not a subject.
//
// The server holds the copy (estate/runtime/inbox_sorter.py, <home>/inbox.db),
// so this file only draws. Data: GET /api/inbox. Type /inbox in the chat to
// fetch and sort again.

function lgInboxRow(r){
  const href = String(r.link || "");
  const open = href.startsWith("https://mail.google.com/")
    // a new tab, so the dashboard stays open behind it
    ? uiLink("Open in Gmail", esc(href)).replace("<a ", '<a target="_blank" rel="noopener noreferrer" ') : "";
  return `<div class="ib-row">
    <span class="ib-why">${esc(r.why)}</span>${open}
    <span class="ib-meta">message ${esc(r.id)} · sorted ${esc(r.sorted_at || "")}</span></div>`;
}

VIEWS.inbox = lgView(() => {
  const d = lgFetch("inbox", "/api/inbox", 10000);
  if (!d) return `<div class="lg">${lgLoading("the sorted inbox")}</div>`;
  if (d.error) return `<div class="lg">${lgFailed(d)}</div>`;
  const off = d.connected ? "" : uiNotice("warn",
    "Gmail is not connected. Type /connect gmail in the chat to sign in, read-only, then /inbox to sort.");
  const empty = d.total ? "" : `<p class="lg-lede">Nothing sorted yet. Type /inbox in the chat to fetch recent mail and sort it.</p>`;
  const groups = (d.categories || []).map(c => {
    const rows = c.rows || [];
    return `${lgSec(c.label, `${lgTok(rows.length)} messages`)}
      <div class="ib-list">${rows.length ? rows.map(lgInboxRow).join("") : `<p class="lg-lede">None.</p>`}</div>`;
  }).join("");
  return `<div class="lg">${off}${empty}${groups}</div>`;
});
