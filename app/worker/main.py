"""Run the worker: wait on the queue and process jobs as they arrive."""

from redis import Redis
from rq import Worker
from rq.serializers import JSONSerializer

from app.core.queue import QUEUE_NAME
from app.logs import configure_logging
from app.worker.config import get_worker_settings


def main() -> None:
    configure_logging()
    connection = Redis.from_url(get_worker_settings().redis_url.get_secret_value())
    worker = Worker(
        [QUEUE_NAME],
        connection=connection,
        serializer=JSONSerializer,
        # After a crash the dead worker still holds the lock on delayed retries. The defaults
        # take over ten minutes to try again; these bring it down to about two.
        worker_ttl=90,
        maintenance_interval=30,
    )
    worker.work(with_scheduler=True)  # the scheduler runs the delayed retries


if __name__ == "__main__":
    main()
