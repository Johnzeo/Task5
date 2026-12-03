
namespace TestTask.Core.Entities;

public class ZoomInterval
{
    public double StartSeconds { get; set; }

    public double EndSeconds { get; set; }

    public int X { get; set; }

    public int Y { get; set; }

    public bool HasEnd { get; set; }
}
