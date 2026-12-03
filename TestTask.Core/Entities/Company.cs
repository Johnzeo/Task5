
namespace TestTask.Core.Entities;

public class Company
{
    public Guid Id { get; set; }

    
    public string Name { get; set; } = string.Empty;

    public string? Language { get; set; }

    public string? Country { get; set; }

    public string? Postcode { get; set; }

    public string? City { get; set; }

    public string? Street { get; set; }

    public string? HouseNo { get; set; }

    public string? Website { get; set; }

    
    
    
    
    
    
    
    
    public int? Status { get; set; }

    
    public string? ImpressumUrl { get; set; }

    public string? LegalName { get; set; }

    public string? PostalAddress { get; set; }

    public string? Handelsregister { get; set; }

    public string? VatNumber { get; set; }

    public string? Phone { get; set; }

    public string? Email { get; set; }

    public string? ResponsiblePerson { get; set; }

    
    public string? RawJson { get; set; }

    public DateTime CreatedAt { get; set; } = DateTime.UtcNow;

    public DateTime UpdatedAt { get; set; } = DateTime.UtcNow;
}
