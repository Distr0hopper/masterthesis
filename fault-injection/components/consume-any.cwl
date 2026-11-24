# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Consume Any
doc: Counts the bytes of one input file without a format and writes them to a report without a format.
baseCommand: [wc, -c]
inputs:
  data:
    type: File
    inputBinding:
      position: 1
stdout: report.txt
outputs:
  report:
    type: stdout
