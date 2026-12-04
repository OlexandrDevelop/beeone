// MAI-051: Special Wear In Use Report. Lots with an expired term are grey; a lot opens its issue document.
frappe.query_reports["Special Wear In Use Report"] = {
    tree: true,
    name_field: "group",
    parent_field: "",
    initial_depth: 3,
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1,
          default: frappe.defaults.get_user_default("Organization") },
        { fieldname: "report_date", label: __("Report Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
        { fieldname: "employee", label: __("Employee"), fieldtype: "Link", options: "Employee" },
        { fieldname: "department", label: __("Department"), fieldtype: "Link", options: "Business Unit" },
        { fieldname: "item", label: __("Item"), fieldtype: "Link", options: "Item" },
        { fieldname: "variant", label: __("Variant"), fieldtype: "Select", reqd: 1, default: "By Employees",
          options: [
              { value: "By Employees", label: __("By Employees") },
              { value: "By Items", label: __("By Items") },
              { value: "Term Expired", label: __("Term Expired") },
          ] },
    ],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (data && cint(data.expired)) return `<span style="color: #8d99a6">${value}</span>`;
        return value;
    },
};
