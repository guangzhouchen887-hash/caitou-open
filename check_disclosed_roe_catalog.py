from program.disclosed_roe import load_catalog


def check_catalog():
    return sum(map(len, load_catalog().values()))


if __name__ == '__main__':
    print(f'Validated {check_catalog()} annual ROE disclosure versions')
