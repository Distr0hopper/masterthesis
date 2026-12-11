# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Produce Any
doc: Produces one placeholder file without a format and has no input, like a packaged MoveApps application.
baseCommand: [sh, -c]
arguments: ["echo placeholder > output.dat"]
inputs: []
outputs:
  data:
    type: File
    outputBinding:
      glob: "output.dat"
