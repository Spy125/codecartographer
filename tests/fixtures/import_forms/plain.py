import pkg.utils


def uses_dotted_path():
    return pkg.utils.helper()


def uses_dotted_class():
    return pkg.utils.Thing.act()
