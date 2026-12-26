"""Test manuel de délivrance du jeton, sans requête sur les vols."""

from shared.opensky_auth import OpenSkyAuth, OpenSkyAuthError


def main():
    try:
        OpenSkyAuth().headers()
    except OpenSkyAuthError as error:
        print(f"ÉCHEC | {error}")
        return 1
    print("OK | OpenSky OAuth2 | Jeton Bearer obtenu")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
