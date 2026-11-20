# A posted Debt Offset is edited in place (П17); its changes are logged.
POSTED_EDITABLE = ["Debt Offset"]
CHANGE_LOG = ["Debt Offset"]

DESK = {
    "settlements": [
        {"doctype": "Debt Offset", "subsection": "Взаємозалік і коригування боргу"},
        {"doctype": "Packaging Return", "subsection": "Зворотна тара"},
    ],
}

POSTED_EDITABLE = [*POSTED_EDITABLE, "Packaging Return"]
