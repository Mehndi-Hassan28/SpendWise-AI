"""Create the versioned local ML artifact when absent using the fixed synthetic seed."""

from app.ml.creator_model import (
    DEFAULT_METADATA_PATH,
    DEFAULT_MODEL_PATH,
    load_creator_model,
    save_creator_model,
    train_creator_model,
)


def main() -> None:
    if DEFAULT_MODEL_PATH.is_file():
        try:
            load_creator_model(DEFAULT_MODEL_PATH, DEFAULT_METADATA_PATH)
        except Exception as exc:
            print(f"Existing model artifact is stale or incompatible ({type(exc).__name__}); regenerating.")
        else:
            print(f"Model artifact is current: {DEFAULT_MODEL_PATH.name}")
            return

    bundle = train_creator_model()
    model_path, metadata_path = save_creator_model(
        bundle,
        model_path=DEFAULT_MODEL_PATH,
        metadata_path=DEFAULT_METADATA_PATH,
    )
    print(f"Generated model artifact: {model_path.name}")
    print(f"Generated model metadata: {metadata_path.name}")


if __name__ == "__main__":
    main()
