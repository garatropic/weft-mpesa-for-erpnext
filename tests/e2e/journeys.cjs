// A green full run must exercise all six journeys, even if a spec is skipped or removed.
module.exports = class JourneyReporter {
	onBegin(_config, suite) {
		this.tests = suite.allTests();
	}

	onEnd(result) {
		if (result.status !== "passed") return;
		const passed = this.tests.filter(
			(t) => t.expectedStatus === "passed" && t.outcome() === "expected",
		);
		if (passed.length !== this.tests.length || passed.length < 6) {
			console.error(`Expected at least six journeys and no skips. Passed ${passed.length} of ${this.tests.length}.`);
			return { status: "failed" };
		}
	}
};
