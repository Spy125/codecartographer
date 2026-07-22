"""Entry point of the simple fixture app."""
import utils
from models import User


def build_user(name):
    cleaned = utils.clean(name)
    return User(cleaned)


def main():
    user = build_user("  Ada  ")
    print(user.greet())


if __name__ == "__main__":
    main()
