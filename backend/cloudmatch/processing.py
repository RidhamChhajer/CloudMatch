"""Safe read-only CSV export for preserved historical task results."""
import csv
import io


def result_csv(result):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["group", "value"])
    for key, amount in result["values"].items():
        safe = "'" + key if key.lstrip().startswith(("=", "+", "-", "@")) or key.startswith(("\t", "\r")) else key
        writer.writerow([safe, amount])
    return output.getvalue()
