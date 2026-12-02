"""The business questions, each one a SQL query over the loaded data.

Dates are stored as ISO text in Panama time, so string comparison sorts correctly
and julianday() gives hour differences.
"""

QUESTIONS = [
    {
        "id": "revenue_by_channel",
        "question": "Which channel brings in the most paid revenue?",
        "sql": """
            SELECT channel, COUNT(*) AS orders, ROUND(SUM(total), 2) AS revenue,
                   ROUND(AVG(total), 2) AS avg_ticket
            FROM orders WHERE paid = 1
            GROUP BY channel ORDER BY revenue DESC""",
    },
    {
        "id": "unpaid",
        "question": "How much money is still pending collection, and where?",
        "sql": """
            SELECT channel, COUNT(*) AS orders, ROUND(SUM(total), 2) AS pending
            FROM orders WHERE paid = 0
            GROUP BY channel ORDER BY pending DESC""",
    },
    {
        "id": "top_products",
        "question": "Which products earn the most?",
        "sql": """
            SELECT i.product, SUM(i.quantity) AS units, ROUND(SUM(i.line_total), 2) AS revenue
            FROM order_items i JOIN orders o ON o.id = i.order_id
            WHERE o.paid = 1
            GROUP BY i.product ORDER BY revenue DESC""",
    },
    {
        "id": "inquiry_topics",
        "question": "What do customers ask about, and how fast do we answer?",
        "sql": """
            SELECT category, COUNT(*) AS inquiries, SUM(is_lead) AS leads,
                   SUM(replied_at IS NULL) AS unanswered,
                   ROUND(AVG((julianday(replied_at) - julianday(created_at)) * 24), 1) AS avg_hours_to_reply
            FROM inquiries GROUP BY category ORDER BY inquiries DESC""",
    },
    {
        "id": "leads_to_follow_up",
        "question": "Which sales leads got no reply and have not ordered since they asked?",
        "sql": """
            SELECT q.source_id, q.created_at, c.name, q.channel, q.category, q.message
            FROM inquiries q JOIN customers c ON c.id = q.customer_id
            WHERE q.is_lead = 1 AND q.replied_at IS NULL
              AND NOT EXISTS (SELECT 1 FROM orders o
                              WHERE o.customer_id = q.customer_id AND o.created_at >= q.created_at)
            ORDER BY q.created_at""",
    },
    {
        "id": "cross_channel_customers",
        "question": "Which customers buy through more than one channel?",
        "sql": """
            SELECT c.name, COUNT(DISTINCT o.channel) AS channels, GROUP_CONCAT(DISTINCT o.channel) AS used,
                   COUNT(*) AS orders, ROUND(SUM(o.total), 2) AS spent
            FROM orders o JOIN customers c ON c.id = o.customer_id
            GROUP BY c.id HAVING channels > 1 ORDER BY spent DESC""",
    },
]


def answer_all(db):
    answers = []
    for q in QUESTIONS:
        cur = db.execute(q["sql"])
        columns = [d[0] for d in cur.description]
        answers.append(
            {"id": q["id"], "question": q["question"], "columns": columns, "rows": [list(r) for r in cur.fetchall()]}
        )
    return answers
