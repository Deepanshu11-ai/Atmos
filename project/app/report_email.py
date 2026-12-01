"""HTML and plain-text versions of the department report delivery email."""

from html import escape


def report_email_bodies(name: str, department: str, credit_balance: int, total_co2e_kg: float) -> tuple[str, str]:
    credits = f"{credit_balance:,}"
    emissions = f"{total_co2e_kg:,.2f}"
    details = "The PDF includes bill analysis, credit usage, and verified payment activity."
    text_body = (
        f"Hi {name},\n\nYour department report for {department} is attached.\n\n"
        f"Estimated emissions: {emissions} kg CO2e\n"
        f"Credits available: {credits}\n\n{details}\n\nThe Atmos team"
    )
    # Inline styles, explicit backgrounds and table layout keep the message
    # readable without external assets or media query support in mail clients.
    html_body = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Your Atmos department report</title>
</head>
<body style="margin:0;padding:0;background-color:#edf2ec;color:#18392b;">
  <div aria-hidden="true" style="display:none;max-height:0;max-width:0;overflow:hidden;mso-hide:all;">Your department report is ready. The full PDF is attached.</div>
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" bgcolor="#edf2ec" style="table-layout:fixed;background-color:#edf2ec;">
    <tr><td align="center" style="padding:24px 12px;">
      <!--[if mso]><table role="presentation" align="center" width="576" cellspacing="0" cellpadding="0" border="0"><tr><td><![endif]-->
      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" bgcolor="#ffffff" style="max-width:576px;table-layout:fixed;background-color:#ffffff;text-align:left;font-family:Arial,Helvetica,sans-serif;">
        <tr><td bgcolor="#103b2c" style="padding:26px 24px 28px;background-color:#103b2c;color:#ffffff;border-bottom:4px solid #a8cf96;">
          <p style="margin:0 0 24px;color:#cbe6bd;font-size:23px;line-height:28px;font-weight:bold;letter-spacing:-1px;">atmos.</p>
          <h1 style="margin:0 0 8px;color:#ffffff;font-family:Georgia,'Times New Roman',serif;font-size:34px;line-height:39px;font-weight:normal;">Your department<br>report is ready.</h1>
          <p style="margin:0;color:#cbe6bd;font-size:15px;line-height:22px;overflow-wrap:anywhere;word-wrap:break-word;">{escape(department)}</p>
        </td></tr>
        <tr><td style="padding:24px 24px 26px;color:#18392b;">
          <p style="margin:0 0 18px;font-size:16px;line-height:25px;overflow-wrap:anywhere;word-wrap:break-word;">Hi {escape(name)}, here’s your department’s carbon snapshot.</p>
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" bgcolor="#f2f6ef" style="table-layout:fixed;background-color:#f2f6ef;">
            <tr><td style="padding:17px 16px;border-bottom:1px solid #d5e2d2;">
              <p style="margin:0 0 4px;color:#436353;font-size:14px;line-height:20px;">Estimated emissions</p>
              <p style="margin:0;color:#18392b;font-size:26px;line-height:32px;font-weight:bold;overflow-wrap:anywhere;">{emissions} <span style="font-size:14px;white-space:nowrap;">kg CO₂e</span></p>
            </td></tr>
            <tr><td style="padding:15px 16px 17px;">
              <p style="margin:0 0 4px;color:#436353;font-size:14px;line-height:20px;">Credits available</p>
              <p style="margin:0;color:#18392b;font-size:22px;line-height:28px;font-weight:bold;overflow-wrap:anywhere;">{credits}</p>
            </td></tr>
          </table>
          <h2 style="margin:22px 0 5px;color:#18392b;font-size:16px;line-height:23px;">Read the full report in the attached PDF</h2>
          <p style="margin:0;color:#436353;font-size:15px;line-height:23px;">{details}</p>
        </td></tr>
        <tr><td style="padding:14px 24px 16px;border-top:1px solid #d5e2d2;color:#436353;font-size:13px;line-height:20px;">The Atmos team</td></tr>
      </table>
      <!--[if mso]></td></tr></table><![endif]-->
    </td></tr>
  </table>
</body>
</html>"""
    return text_body, html_body
