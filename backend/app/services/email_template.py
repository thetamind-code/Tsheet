"""Themed HTML for notification emails: the app's own colours (navy primary, brass accent, paper background),
built with inline styles and tables so it renders the same in Gmail, Outlook and Apple Mail."""
from html import escape

from app.core.config import settings

PAPER, SURFACE, INK, INK_SOFT = "#F4F5F1", "#FFFFFF", "#16213A", "#5B6579"
PRIMARY, PRIMARY_SOFT, BRASS, LINE = "#23345A", "#EBEEF4", "#7F5923", "#E1E3DC"
FONT = "-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def _p(text: str) -> str:
    return f'<p style="margin:0 0 14px;font-size:14px;line-height:1.55;color:{INK};">{escape(text)}</p>'


def table(headers: list[str], rows: list[list[str]], right: tuple[int, ...] = ()) -> str:
    """A bordered table, one `<tr>` per row. Cells are plain text (escaped here)."""
    th = "".join(
        f'<th align="{"right" if i in right else "left"}" style="padding:9px 12px;background:{PRIMARY_SOFT};color:{PRIMARY};'
        f'font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.04em;border-bottom:1px solid {LINE};">{escape(h)}</th>'
        for i, h in enumerate(headers))
    body = ""
    for r in rows:
        tds = "".join(
            f'<td align="{"right" if i in right else "left"}" style="padding:10px 12px;font-size:14px;color:{INK};'
            f'border-bottom:1px solid {LINE};{"font-weight:600;" if i == 0 else ""}">{escape(c)}</td>'
            for i, c in enumerate(r))
        body += f"<tr>{tds}</tr>"
    return (f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border:1px solid {LINE};'
            f'border-collapse:collapse;margin:4px 0 18px;background:{SURFACE};"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>')


def wrap(title: str, content_html: str, *, button: tuple[str, str] | None = None) -> str:
    """Page chrome around the content: navy header, white card on paper, brass rule, footer."""
    btn = ""
    if button:
        label, url = button
        btn = (f'<p style="margin:6px 0 0;"><a href="{escape(url)}" style="display:inline-block;background:{PRIMARY};color:#FFFFFF;'
               f'text-decoration:none;font-size:14px;font-weight:600;padding:10px 18px;border-radius:6px;">{escape(label)}</a></p>')
    return (
        f'<!doctype html><html><body style="margin:0;padding:0;background:{PAPER};font-family:{FONT};">'
        f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:{PAPER};padding:24px 12px;"><tr><td align="center">'
        f'<table role="presentation" width="600" cellspacing="0" cellpadding="0" style="max-width:600px;width:100%;">'
        f'<tr><td style="background:{PRIMARY};padding:16px 24px;border-radius:8px 8px 0 0;color:#FFFFFF;font-size:18px;font-weight:700;">Tsheet</td></tr>'
        f'<tr><td style="height:3px;background:{BRASS};line-height:3px;font-size:0;">&nbsp;</td></tr>'
        f'<tr><td style="background:{SURFACE};padding:24px;border:1px solid {LINE};border-top:0;">'
        f'<h1 style="margin:0 0 14px;font-size:17px;color:{INK};">{escape(title)}</h1>{content_html}{btn}</td></tr>'
        f'<tr><td style="padding:14px 24px;font-size:12px;color:{INK_SOFT};">Sent by Tsheet. You can change which notifications you get in Notification Settings.</td></tr>'
        f'</table></td></tr></table></body></html>'
    )


def simple(title: str, message: str) -> str:
    """Themed version of a plain notification message."""
    paras = "".join(_p(line) for line in message.split("\n") if line.strip())
    return wrap(title, paras, button=("Open Tsheet", settings.FRONTEND_URL))


def overdue_digest(manager_name: str, people: list[dict]) -> str:
    """people: [{name, weeks: [str], oldest_days: int}], one table row per employee."""
    rows = [[p["name"], ", ".join(p["weeks"]), f"{p['oldest_days']} day{'s' if p['oldest_days'] != 1 else ''}"] for p in people]
    n = len(people)
    content = (
        _p(f"Hi {manager_name},")
        + _p(f"{n} {'people who report' if n != 1 else 'person who reports'} to you "
             f"{'have' if n != 1 else 'has'} timesheets that are still not submitted:")
        + table(["Employee", "Overdue week(s)", "Overdue for"], rows, right=(2,))
        + _p("Please follow up with them.")
    )
    return wrap("Overdue timesheets in your team", content, button=("Open Tsheet", settings.FRONTEND_URL))
