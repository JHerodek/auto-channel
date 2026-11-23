import multiprocessing

from autochannel.cli import main

if __name__ == "__main__":
    # No executável congelado (Windows), um processo filho do `multiprocessing` reabriria este
    # script e subiria um segundo servidor. `freeze_support()` faz o filho rodar o trabalho dele.
    multiprocessing.freeze_support()
    raise SystemExit(main())
