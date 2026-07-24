SECTION_BY_URL_NAME = {
    "product_list": "products",
    "product_detail": "products",
    "product_create": "products",
    "product_update": "products",
    "product_delete_confirm": "products",
    "product_delete": "products",
    "product_sold_confirm": "products",
    "product_mark_sold": "products",
    "product_my_list": "my_products",
    "conversation_list": "messages",
    "conversation_detail": "messages",
    "conversation_start": "messages",
    "wallet_dashboard": "wallet",
    "transfer_create": "wallet",
    "report_list": "reports",
    "report_user": "reports",
    "report_product": "reports",
    "report_message": "reports",
    "moderator_block_user": "reports",
    "moderator_activate_user": "reports",
}


def active_section(request):
    match = getattr(request, "resolver_match", None)
    url_name = getattr(match, "url_name", "")
    return {"active_section": SECTION_BY_URL_NAME.get(url_name, "")}
