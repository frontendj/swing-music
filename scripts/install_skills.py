"""Link the skills in this checkout into the user’s ~/.agents/skills directory."""

from pathlib import Path


def main():
    repo = Path(__file__).resolve().parents[1]
    target = Path.home() / ".agents" / "skills"
    sources = sorted(path.parent for path in (repo / ".agents" / "skills").glob("*/SKILL.md"))
    if not sources:
        raise SystemExit("No skills found in this checkout")

    # Check every destination before installing any links.
    pending = []
    for source in sources:
        dest = target / source.name
        if dest.is_symlink() and dest.resolve() == source:
            print(f"Already linked: {dest}")
        elif dest.exists() or dest.is_symlink():
            raise SystemExit(f"Existing skill at {dest}. Move it aside before installing.")
        else:
            pending.append((source, dest))

    target.mkdir(parents=True, exist_ok=True)
    for source, dest in pending:
        dest.symlink_to(source, target_is_directory=True)
        print(f"Linked {dest} -> {source}")


if __name__ == "__main__":
    main()
