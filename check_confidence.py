"""Check the configured speech flag without importing Gradio or the search engine."""

import argparse
import logging
import os
import sys
import time
from importlib import metadata


class SafeSdkLog(logging.Handler):
    """Extract only status integers and exception types. Never format SDK messages."""

    def emit(self, record):
        args = record.args
        if not isinstance(args, tuple):
            return
        if record.name == "httpx" and len(args) == 5 and record.msg.startswith("HTTP Request:"):
            status = args[3]
            if type(status) is int and 100 <= status <= 599:
                print(f"Sync HTTP status: {status}")
        elif record.name.startswith("confidence."):
            for arg in args:
                if isinstance(arg, Exception):
                    print(f"SDK exception: {type(arg).__name__}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--debug", action="store_true", help="Show sanitized SDK diagnostics")
    debug = parser.parse_args().debug
    # SDK messages may contain request identifiers, even at warning level.
    logging.basicConfig(handlers=[SafeSdkLog() if debug else logging.NullHandler()], force=True)
    if debug:
        logging.getLogger("httpx").setLevel(logging.INFO)
        print(f"Python: {sys.executable} ({sys.version.split()[0]})")
        for package in (
            "confidence-openfeature-provider",
            "openfeature-sdk",
            "python-dotenv",
            "grpcio",
            "protobuf",
        ):
            try:
                version = metadata.version(package)
            except metadata.PackageNotFoundError:
                version = "missing"
            print(f"{package}: {version}")

    inherited = set(os.environ)
    try:
        from find_the_moment import feature_flags
    except ImportError as exc:
        print(f"Configuration import failed: {type(exc).__name__}")
        return 1

    diagnostics = feature_flags.Diagnostics() if debug else None
    if debug:
        print(
            f"Environment file: {feature_flags.ENV_FILE} (exists: {feature_flags.ENV_FILE.is_file()})"
        )
        for key in (
            "CONFIDENCE_CLIENT_SECRET",
            "CONFIDENCE_ENCRYPTION_KEY",
            "CONFIDENCE_FLAG_NAME",
            "CONFIDENCE_USER_ID",
        ):
            source = "shell (takes precedence)" if key in inherited else ".env"
            if key not in os.environ:
                source = "unset"
            print(f"{key}: {source}, present={bool(os.getenv(key, '').strip())}")

    user = feature_flags.user_id()
    start = time.monotonic()
    result = feature_flags.resolve_search_method(user, diagnostics=diagnostics)
    if diagnostics:
        print(f"Resolution time: {time.monotonic() - start:.2f}s")
        print(f"Readiness timeout reached: {diagnostics.timed_out}")
        print(f"Confidence readiness: {diagnostics.provider}")
        print(f"OpenFeature readiness: {diagnostics.openfeature}")
        print(f"Exception type: {diagnostics.exception}")
        print(f"OpenFeature evaluation error: {diagnostics.evaluation_error}")
    print(f"Flag name: {feature_flags.flag_name()}")
    print(f"Test user ID: {user}")
    print(f"Resolved Boolean: {str(result.enabled).lower()}")
    print(f"Effective search method: {result.method}")
    print(f"Resolution source: {result.source}")
    return 0 if result.source == "Confidence" else 1


if __name__ == "__main__":
    raise SystemExit(main())
