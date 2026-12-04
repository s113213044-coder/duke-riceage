import secrets

import click
from flask import Blueprint, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash

from workflow import database, is_admin_account, signed_in_account


admin = Blueprint("admin", __name__, url_prefix="/admin")
PAGE_SIZE = 50
VIEWS = {
    "products": (
        "商品表",
        """SELECT p.barcode, p.name, COUNT(a.inventory_id) AS in_stock
           FROM products AS p LEFT JOIN active_inventory AS a USING (barcode)
           GROUP BY p.barcode, p.name""",
        "barcode",
        (("barcode", "條碼"), ("name", "品名"), ("in_stock", "目前在庫件數")),
    ),
    "inventory": (
        "庫存明細",
        """SELECT i.inventory_id, i.barcode, p.name, i.expiry_date, owner.username AS owner,
                  depositor.username AS depositor, COALESCE(placed.storage_area, 'unassigned') AS area,
                  CASE WHEN a.inventory_id IS NULL THEN '已取出' ELSE '在庫' END AS status
           FROM inventory AS i JOIN products AS p USING (barcode)
           LEFT JOIN active_inventory AS a USING (inventory_id)
           LEFT JOIN inventory_owners AS o USING (inventory_id)
           LEFT JOIN accounts AS owner ON owner.account_id = o.account_id
           LEFT JOIN operations AS placed ON placed.inventory_id = i.inventory_id
              AND placed.action = 'in' AND placed.status = 'confirmed'
           LEFT JOIN accounts AS depositor ON depositor.account_id = placed.account_id""",
        "inventory_id DESC",
        (("inventory_id", "庫存編號"), ("barcode", "條碼"), ("name", "品名"), ("expiry_date", "截止日期"),
         ("owner", "私人擁有者"), ("depositor", "登錄人"), ("area", "分區"), ("status", "狀態")),
    ),
    "accounts": (
        "帳號",
        """SELECT a.account_id, a.username,
                  CASE WHEN m.account_id IS NULL THEN '一般' ELSE '管理員' END AS role
           FROM accounts AS a LEFT JOIN admin_accounts AS m USING (account_id)""",
        "account_id",
        (("account_id", "帳號編號"), ("username", "帳號"), ("role", "角色")),
    ),
    "operations": (
        "操作紀錄",
        """SELECT o.operation_id, a.username AS operator, o.action, o.status, o.barcode, o.name,
                  o.inventory_id, o.expiry_date, o.private, o.storage_area AS area,
                  o.created_at, o.finished_at
           FROM operations AS o JOIN accounts AS a USING (account_id)""",
        "created_at DESC, operation_id DESC",
        (("operation_id", "操作編號"), ("operator", "操作者"), ("action", "操作"), ("status", "狀態"),
         ("barcode", "條碼"), ("name", "品名"), ("inventory_id", "庫存編號"), ("expiry_date", "截止日期"),
         ("private", "私人"), ("area", "分區"), ("created_at", "申請時間（UTC）"), ("finished_at", "完成時間（UTC）")),
    ),
    "manufacture": (
        "製造日期紀錄",
        """SELECT m.operation_id, o.barcode, o.name, m.manufactured_on, m.remember, m.period, m.unit, o.status
           FROM operation_manufacture AS m JOIN operations AS o USING (operation_id)""",
        "manufactured_on DESC, operation_id",
        (("operation_id", "操作編號"), ("barcode", "條碼"), ("name", "品名"),
         ("manufactured_on", "製造日期"), ("remember", "記住保存期限"), ("period", "期限數值"),
         ("unit", "單位"), ("status", "操作狀態")),
    ),
    "shelf-life": (
        "保存期限",
        """SELECT s.barcode, p.name, s.period, s.unit, s.last_manufactured_on
           FROM product_shelf_life AS s JOIN products AS p USING (barcode)""",
        "barcode",
        (("barcode", "條碼"), ("name", "品名"), ("period", "期限數值"),
         ("unit", "單位"), ("last_manufactured_on", "最近使用的製造日期")),
    ),
    "edits": (
        "效期修改紀錄",
        """SELECT e.edit_id, e.inventory_id, p.name, a.username AS editor, e.old_expiry, e.new_expiry, e.edited_at
           FROM inventory_edits AS e JOIN accounts AS a USING (account_id)
           JOIN inventory AS i USING (inventory_id) JOIN products AS p USING (barcode)""",
        "edited_at DESC, edit_id DESC",
        (("edit_id", "編號"), ("inventory_id", "庫存編號"), ("name", "品名"), ("editor", "修改者"),
         ("old_expiry", "原效期"), ("new_expiry", "新效期"), ("edited_at", "修改時間（UTC）")),
    ),
}

LABELS = {
    "action": {"in": "入庫", "out": "取出"},
    "status": {"pending": "待確認", "confirmed": "已確認", "cancelled": "已取消"},
    "area": {"freezer": "冷凍室", "upper": "冷藏上層", "lower": "冷藏下層", "door": "冰箱門架", "unassigned": "未分區"},
    "unit": {"months": "月", "days": "天"},
    "private": {0: "否", 1: "是"},
    "remember": {0: "否", 1: "是"},
}


def is_admin():
    with database() as db:
        account = signed_in_account(db)
        return account is not None and is_admin_account(db, account["account_id"])


@admin.cli.command("access")
@click.argument("username")
@click.option("--revoke", is_flag=True, help="Remove admin access for this account.")
def access(username, revoke):
    with database(write=True) as db:
        account = db.execute("SELECT account_id FROM accounts WHERE username = ?", (username,)).fetchone()
        if account is None:
            raise click.ClickException("Account not found.")
        if revoke:
            db.execute("DELETE FROM admin_accounts WHERE account_id = ?", (account["account_id"],))
        else:
            db.execute("INSERT OR IGNORE INTO admin_accounts VALUES (?)", (account["account_id"],))
    click.echo("Admin access revoked." if revoke else "Admin access granted.")


@admin.cli.command("reset-password")
@click.argument("username")
def reset_password(username):
    """Give a user who forgot their password a temporary one."""
    temporary = secrets.token_urlsafe(9)
    with database(write=True) as db:
        updated = db.execute("UPDATE accounts SET password_hash = ? WHERE username = ?",
                             (generate_password_hash(temporary), username)).rowcount
        if not updated:
            raise click.ClickException("Account not found.")
        db.execute("DELETE FROM login_failures WHERE username = ?", (username,))
    click.echo(f"Temporary password for {username}: {temporary}")
    click.echo("Ask the user to sign in and change it under 帳號設定.")


@admin.get("/")
def dashboard():
    if not is_admin():
        signed_in = bool(session.get("account_id"))
        message = "此帳號沒有管理權限。" if signed_in else "請先登入冰箱網站。"
        return render_template("admin.html", message=message), 403 if signed_in else 401

    selected = request.args.get("table", "products")
    if selected not in VIEWS:
        return redirect(url_for("admin.dashboard"))
    title, query, ordering, columns = VIEWS[selected]
    search = request.args.get("q", "").strip()[:120]
    page = max(1, request.args.get("page", 1, type=int))
    where = ""
    params = ()
    if search:
        where = " WHERE " + " OR ".join(f"instr(lower(CAST({field} AS TEXT)), lower(?)) > 0" for field, _ in columns)
        params = (search,) * len(columns)
    with database() as db:
        total = db.execute(f"SELECT COUNT(*) FROM ({query}){where}", params).fetchone()[0]
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(page, pages)
        rows = db.execute(
            f"SELECT * FROM ({query}){where} ORDER BY {ordering} LIMIT ? OFFSET ?",
            (*params, PAGE_SIZE, (page - 1) * PAGE_SIZE),
        ).fetchall()
    data = [[LABELS.get(field, {}).get(row[field], row[field]) for field, _ in columns] for row in rows]
    return render_template(
        "admin.html", views=VIEWS, selected=selected, title=title, columns=columns, data=data,
        search=search, total=total, page=page, pages=pages, username=session["username"],
    )


@admin.after_request
def prevent_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response
