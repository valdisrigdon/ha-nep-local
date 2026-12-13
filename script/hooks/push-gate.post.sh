# shellcheck shell=bash
# Sourced by script/push-gate after lint-check and type-check pass, so every push also runs the integration's tests.
#
# Only tests/ runs here: it takes a few seconds, while script/tests/, the template's own tooling tests, takes nearly a
# minute and only changes with a template sync, which CI covers. Push without the gate with git push --no-verify.

log_header "Running the integration tests before the push"
if ! "$SCRIPT_DIR/test" tests -q -x; then
    die "the integration tests failed; fix them, commit, and push again"
fi
