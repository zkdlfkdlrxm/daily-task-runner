# Daily task runner

A generic launcher for an operator-supplied private task.

Only the launcher and its workflow are public. The task program and its settings
are supplied through encrypted GitHub Actions repository secrets named
`JOB_PROGRAM` and `JOB_SETTINGS`. They are never committed to this repository.

The launcher checks the task package integrity, runs it in a temporary directory,
and checks a private completion marker. Child output and errors are never sent
to the public workflow log. No task files, screenshots, caches, or artifacts
are uploaded. The only task result published is success or failure.

The workflow uses a standard hosted runner. It can run daily or be dispatched by
the owner. There are no pull-request execution triggers. Checkout credentials
are not persisted and the workflow token has read-only repository access.

Only trusted owners should be allowed to edit this launcher and its workflow.
Never add private configuration, task data, or credentials to commits, workflow
inputs, issues, or artifacts.
