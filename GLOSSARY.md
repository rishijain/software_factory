# Software factory

A factory that takes features for separate projects and turns them into reviewed changes for an engineer to merge.

## Language

**Backlog**:
Features the engineer has noted but not yet handed to the factory.

**Queue**:
Features the engineer has handed to the factory that have not yet become jobs.

**Source**:
A place the engineer hands work to the factory from.
_Avoid_: Intake, adapter

**Orchestrator**:
The long-running program that takes work from the queue and drives each job to its end without a person starting it.
_Avoid_: Daemon, runner

**Job**:
One request for one project, on its way from the queue to a change the engineer can merge.
_Avoid_: Task, ticket

**Code job**:
A job whose change is to a project's software.

**Research job**:
A job whose change is what was found out about the engineer's question, added to a research project.
_Avoid_: Research task

**Research project**:
A project that holds research results rather than software.

**Publish**:
To hand a job's finished change to the engineer to merge.
_Avoid_: Deliver, ship

**Step**:
One piece of a job's work that succeeds, fails or is retried as a whole, such as the build or a single review.
_Avoid_: Stage

**Slot**:
A place for one running job. The number of slots limits how many jobs run at once.

**Track**:
A group of related jobs that run one at a time, each building on the last, and are published as one change unless the engineer merges part way.

**Sandbox**:
The confined place where agents and a project's tests run, walled off from the engineer's machine.
_Avoid_: Box, container

**Limit wait**:
The time the whole factory stands still because a usage limit or spending cap has been reached, ending on its own.
_Avoid_: Pause

**Declaration**:
A project's statement of what it needs and may reach for its work to run in a sandbox.
_Avoid_: Config, settings

**Project approval**:
The engineer's consent to a project's declaration and to what its CI exposes, which lapses when either changes.
_Avoid_: Approval (on its own, that is the approver's step in a job)

**Template**:
A project's prepared starting point for new sandboxes.
_Avoid_: Snapshot, image
