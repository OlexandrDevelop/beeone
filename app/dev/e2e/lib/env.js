// Site and users of a run; run.sh takes them from the leased pool stack (or from E2E_* given by hand).
const ENV = {
	url: (process.env.E2E_URL || "").replace(/\/$/, ""),
	user: process.env.E2E_USER,
	password: process.env.E2E_PASSWORD,
	admin_password: process.env.E2E_ADMIN_PASSWORD,
};

module.exports = { ENV };
