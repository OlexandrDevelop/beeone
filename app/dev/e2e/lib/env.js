// Site and users of a run; run.sh takes them from the leased pool stack (or from E2E_* given by hand).
const ENV = {
	url: (process.env.E2E_URL || "").replace(/\/$/, ""),
	user: process.env.E2E_USER,
	password: process.env.E2E_PASSWORD,
	admin_password: process.env.E2E_ADMIN_PASSWORD,
};

// the commits the run goes on (run.sh: HiveFirm worktree of the lease, beeone in the frappe container of the stack)
const SNAPSHOT = {
	beeone_app: process.env.E2E_HIVEFIRM_SHA || "невідомо",
	beeone: process.env.E2E_BEEONE_SHA || "невідомо",
	site: ENV.url,
};

module.exports = { ENV, SNAPSHOT };
