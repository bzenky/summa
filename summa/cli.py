import argparse
import dataclasses
import sys

from summa import playlists, youtube
from summa.config import Length, Settings
from summa.store import Job, Source, Status, Store
from summa.summarize import OllamaUnavailable, SummaryError, new_client
from summa.worker import process


def _print_job(job: Job) -> None:
    print(f"{job.title or job.video_id}  [{job.status}]")
    if job.error:
        print(f"Error: {job.error}")
    if job.summary:
        if job.summary.language:
            print(f"Language: {job.summary.language}")
        print("\nTopics")
        for t in job.summary.topics:
            print(f"  {t.start or '--:--'}  {t.title}: {t.explanation}")
        print(f"\n{job.summary.summary}")


def _add(store: Store, args) -> int:
    settings = Settings.from_env()
    for url in args.urls:
        if youtube.parse_playlist_id(url):
            r = playlists.queue(store, url, args.lang, args.source, args.length, settings.cookies)
            print(f"{r.title or url}: queued {r.queued}, already summarized {r.skipped}, "
                  f"left for the next run {r.remaining}")
        else:
            job = store.enqueue(url, args.lang, args.source, args.length)
            print(f"{job.id}\t{job.status}\t{job.video_id}")
    return 0


def _run(store: Store, args) -> int:
    settings = Settings.from_env()
    job = store.enqueue(args.url, args.lang, args.source, args.length)
    if claimed := store.claim(job.id):
        with new_client() as client:
            process(claimed, store, settings, client)
    job = store.get(job.id)
    _print_job(job)
    return 0 if job.status in (Status.DONE, Status.NO_CAPTIONS) else 1


def _list(store: Store, args) -> int:
    for j in store.list_jobs():
        print(f"{j.id}\t{j.status}\t{j.video_id}\t{j.title or ''}")
    return 0


def _show(store: Store, args) -> int:
    job = store.get(args.id)
    if job is None:
        print(f"No job {args.id}", file=sys.stderr)
        return 1
    _print_job(job)
    return 0


def _eval(store: Store, args) -> int:
    from summa import evals

    settings = dataclasses.replace(Settings.from_env(), length=args.length)
    directory = settings.db_path.parent / "evals"
    if args.compare:
        a, b = (evals.load(evals.find(name, directory)) for name in args.compare)
        print(f"{a['label'] or 'A'} ({a['model']}, {a['commit']}) → "
              f"{b['label'] or 'B'} ({b['model']}, {b['commit']})\n")
        print(evals.compare(a, b))
        return 0
    rows = []

    def show(result) -> None:
        row = (result.title or result.video_id, evals.cells(dataclasses.asdict(result.score)))
        print(f"  {row[0]}: {'  '.join(row[1])}", flush=True)
        rows.append(row)

    print(f"Summarizing saved transcripts with {settings.model} ({settings.length})...", flush=True)
    try:
        with new_client() as client:
            results = evals.run(
                store, settings, client, args.video, not args.ignore_chapters, on_result=show
            )
    except (OllamaUnavailable, SummaryError) as e:
        print(f"Eval stopped: {e}", file=sys.stderr)
        return 1
    if not results:
        print("No saved transcripts to evaluate.", file=sys.stderr)
        return 1
    path = evals.save(results, settings, args.label, directory)
    print(f"\n{evals.table(rows)}\n\nSaved to {path}")
    return 0


def _serve(store: Store, args) -> int:
    import subprocess

    import uvicorn

    from summa import web
    from summa.app import LOOPBACK, create_app

    try:
        web.build()
    except subprocess.CalledProcessError:
        print("Building the web UI failed. See the npm output above.", file=sys.stderr)
        return 1
    if args.host not in LOOPBACK:
        print(
            f"Warning: serving on {args.host} with no authentication. Anyone who can reach "
            "this port can read and change your jobs.",
            file=sys.stderr,
        )
    uvicorn.run(create_app(host=args.host), host=args.host, port=args.port)
    return 0


def _source_flag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--audio", dest="source", action="store_const", const=Source.AUDIO,
        default=Source.CAPTIONS, help="transcribe the audio instead of using YouTube captions",
    )


def _length_flag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--length", type=Length, choices=list(Length), default=Length.STANDARD,
        help="how much the summary holds (default: standard)",
    )


def main(argv: list[str] | None = None) -> int:
    try:
        settings = Settings.from_env()
    except ValueError as e:
        print(f"Bad configuration: {e}", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(prog="summa", description="Local YouTube summarizer")
    default_language = settings.language
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", help="queue videos or playlists for the server's worker")
    add.add_argument("urls", nargs="+")
    add.add_argument("--lang", default=default_language, help="summary language, or 'auto'")
    _source_flag(add)
    _length_flag(add)
    add.set_defaults(func=_add)
    run = sub.add_parser("run", help="summarize one video now, without a server")
    run.add_argument("url")
    run.add_argument("--lang", default=default_language, help="summary language, or 'auto'")
    _source_flag(run)
    _length_flag(run)
    run.set_defaults(func=_run)
    sub.add_parser("list", help="list saved jobs").set_defaults(func=_list)
    show = sub.add_parser("show", help="show one job")
    show.add_argument("id", type=int)
    show.set_defaults(func=_show)
    ev = sub.add_parser("eval", help="score summaries of the saved transcripts")
    ev.add_argument("--video", action="append", default=[], metavar="ID",
                    help="only this video (repeatable)")
    ev.add_argument("--label", default="", help="name for this run's results file")
    ev.add_argument("--ignore-chapters", action="store_true",
                    help="split long videos evenly even when they have chapters")
    _length_flag(ev)
    ev.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"),
                    help="compare two saved runs instead of running one")
    ev.set_defaults(func=_eval)
    serve = sub.add_parser("serve", help="run the web page and worker")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(func=_serve)
    args = parser.parse_args(argv)
    try:
        return args.func(Store(settings.db_path), args)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
