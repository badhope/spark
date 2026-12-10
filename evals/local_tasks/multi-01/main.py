from src.files import read_text


def main(argv):
    if not argv:
        return 1
    print(read_text(argv[0]))
    return 0
