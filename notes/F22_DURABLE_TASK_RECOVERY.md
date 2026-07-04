# F22_DURABLE_TASK_RECOVERY Notes

- Added durable task attempt metadata for recovery and retry visibility.
- Startup recovery resubmits queued tasks and requeues stale running tasks.
- Provider failures retry automatically until max_attempts is reached.
- Manual retry is limited to failed tasks and reruns from saved prompt/context.
