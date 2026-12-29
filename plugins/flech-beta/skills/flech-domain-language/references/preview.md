# Private CONTEXT.md review

Use the bundled [Git checker](../scripts/glossary-review.py) with Python 3.9 or newer. Run from the verified repository root. Set CHECKER to the absolute path of that bundled file and WORKSPACE_ID to the verified workspace ID. Keep the working folder private and outside version control.

```sh
PRIVATE_DIR=$(mktemp -d)
python3 -I "$CHECKER" "$WORKSPACE_ID" > "$PRIVATE_DIR/pin.json"
```

The pin records a credential-free origin, path, commit, blob and SHA-256. Check the agreed commit. If the file, index or repository differs, compare locally and leave the changes in place.

In Knowledge → Ontology → Domain language, choose Preview CONTEXT.md. Select the local file, the Git pin and optionally the last verified review for the same workspace and repository. The browser reads the file locally. Keep file contents, pins, mappings and downloads out of chat, the board and remote tools.

Check source locations, ambiguous senses, missing rows, changed definitions and unsupported lines. A missing row calls for review. Never retire or propose terms automatically. A comparison alone ends here. When a reviewed candidate is requested, select a confirmed sense for each row and download the review to the private directory. Check the export against the pinned checkout.

```sh
python3 -I "$CHECKER" "$WORKSPACE_ID" --review "$PRIVATE_DIR/CONTEXT.review.json" --candidate "$PRIVATE_DIR/CONTEXT.candidate.md"
```

Inspect the diff locally. Unchanged content must round-trip byte for byte. A successful check compares the chosen snapshot to Git. Recheck workspace access and the selected confirmed revisions before a separate approved write. Stop the write on any mismatch. Only a reviewed Git change can replace the file. Roll back using the last verified mapping and a proposed Git revert. Restoring a prior Flech definition requires a new proposal.
