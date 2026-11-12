app_name = "hivefirm"
app_title = "HiveFirm"
app_publisher = "HiveFirm"
app_description = "HiveFirm ERP on BeeOne"
app_email = "dev@hivefirm.local"
app_license = "mit"

required_apps = ["frappe"]

after_install = "hivefirm.core.install.after_install"
