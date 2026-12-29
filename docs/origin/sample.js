// Recorded with examples/origin/record.py
const originSamples = {
  "checkout": {
    "release": "v2",
    "job": "cpu",
    "image": "python312",
    "attempt": 1,
    "format": "stratum.run.v1",
    "process": "c20f5ad066943028",
    "wheel": "64ad27da3391c0146fb70bedc4b9409560b97350f29787c387e2f9a1aa2a2634",
    "checks": [
      {
        "id": "scale",
        "module": "rankkit.score",
        "symbol": "Scale.apply",
        "mode": "wheel",
        "outcome": "passed",
        "location": "checkout",
        "line": 2,
        "file": "4795dadc230755711aacab6ee069071dc04225fbf751371133631b7152ee3b64",
        "verified": true,
        "wheel_file": null
      },
      {
        "id": "normalize",
        "module": "rankkit.score",
        "symbol": "normalize",
        "mode": "wheel",
        "outcome": "passed",
        "location": "checkout",
        "line": 5,
        "file": "4795dadc230755711aacab6ee069071dc04225fbf751371133631b7152ee3b64",
        "verified": true,
        "wheel_file": null
      }
    ]
  },
  "isolated": {
    "release": "v2",
    "job": "cpu",
    "image": "python312",
    "attempt": 1,
    "format": "stratum.run.v1",
    "process": "cc72b10ccdaba279",
    "wheel": "64ad27da3391c0146fb70bedc4b9409560b97350f29787c387e2f9a1aa2a2634",
    "checks": [
      {
        "id": "scale",
        "module": "rankkit.score",
        "symbol": "Scale.apply",
        "mode": "wheel",
        "outcome": "passed",
        "location": "install",
        "line": 2,
        "file": "4795dadc230755711aacab6ee069071dc04225fbf751371133631b7152ee3b64",
        "verified": true,
        "wheel_file": "4795dadc230755711aacab6ee069071dc04225fbf751371133631b7152ee3b64"
      },
      {
        "id": "normalize",
        "module": "rankkit.score",
        "symbol": "normalize",
        "mode": "wheel",
        "outcome": "passed",
        "location": "install",
        "line": 5,
        "file": "4795dadc230755711aacab6ee069071dc04225fbf751371133631b7152ee3b64",
        "verified": true,
        "wheel_file": "4795dadc230755711aacab6ee069071dc04225fbf751371133631b7152ee3b64"
      }
    ]
  },
  "unseen": {
    "release": "v2",
    "job": "cpu",
    "image": "python312",
    "attempt": 1,
    "format": "stratum.run.v1",
    "process": "114254110f445f22",
    "wheel": "64ad27da3391c0146fb70bedc4b9409560b97350f29787c387e2f9a1aa2a2634",
    "checks": [
      {
        "id": "scale",
        "module": "rankkit.score",
        "symbol": "new_Scale.apply",
        "mode": "wheel",
        "outcome": "passed",
        "location": "unseen",
        "line": null,
        "file": null,
        "verified": false,
        "wheel_file": null
      },
      {
        "id": "normalize",
        "module": "rankkit.score",
        "symbol": "new_normalize",
        "mode": "wheel",
        "outcome": "passed",
        "location": "unseen",
        "line": null,
        "file": null,
        "verified": false,
        "wheel_file": null
      }
    ]
  }
};
