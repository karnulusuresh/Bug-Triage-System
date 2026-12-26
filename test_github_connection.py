
import logging

from src.ingestion.github_client import GitHubClient


logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(message)s"
)


def main():

    print("=" * 60)
    print("PHASE 1A - GITHUB API CONNECTIVITY TEST")
    print("=" * 60)

    client = GitHubClient()

    try:
        result = client.check_connection()

        print("\nREST API:", result["rest_api"])
        print("GraphQL API:", result["graphql_api"])

        print("\nRepository:", result["repository"])
        print("Stars:", result["stars"])
        print("Open issues:", result["open_issues"])
        print("Default branch:", result["default_branch"])

        print("\nGitHub connectivity verified.")

    except Exception as exc:
        print("\nGitHub connectivity failed.")
        print("Error:", str(exc))
        raise


if __name__ == "__main__":
    main()
