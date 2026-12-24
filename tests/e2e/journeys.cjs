// A green full run must exercise all eight journeys, even if a spec is skipped or removed.
module.exports = class JourneyReporter {
	onBegin(_config, suite) {
		this.tests = suite.allTests();
	}

	onEnd(result) {
		if (result.status !== "passed") return;
		const passed = this.tests.filter(
			(t) => t.expectedStatus === "passed" && t.outcome() === "expected",
		);
		if (passed.length !== this.tests.length || passed.length < 8) {
			console.error(`Expected at least eight journeys and no skips. Passed ${passed.length} of ${this.tests.length}.`);
			return { status: "failed" };
		}
	}
};
