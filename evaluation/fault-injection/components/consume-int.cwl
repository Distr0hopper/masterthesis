# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Consume Int
doc: Takes one integer and no file - a port that is not a data port (X1).
baseCommand: [echo]
inputs:
  count:
    type: int
    inputBinding:
      position: 1
stdout: report.txt
outputs:
  report:
    type: stdout
