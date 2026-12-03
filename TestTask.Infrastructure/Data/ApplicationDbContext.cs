
using Microsoft.EntityFrameworkCore;
using TestTask.Core.Entities;

namespace TestTask.Infrastructure.Data;

public class ApplicationDbContext : DbContext
{
    public ApplicationDbContext(
        DbContextOptions<ApplicationDbContext> options)
        : base(options)
    {
    }

    public DbSet<Video> Videos => Set<Video>();

    public DbSet<Company> Companies => Set<Company>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        base.OnModelCreating(modelBuilder);

        
        modelBuilder.Entity<Video>(entity =>
        {
            entity.ToTable("videos");

            entity.HasKey(v => v.Id);

            entity.Property(v => v.CompanyName)
                .IsRequired()
                .HasMaxLength(200);

            entity.HasIndex(v => v.CompanyName)
                .IsUnique();

            entity.Property(v => v.FilePath)
                .IsRequired();

            entity.Property(v => v.VideoUrl)
                .IsRequired();

            entity.Property(v => v.CreatedAt)
                .IsRequired();

            entity.Property(v => v.UpdatedAt)
                .IsRequired();
        });

        
        modelBuilder.Entity<Company>(entity =>
        {
            entity.ToTable("companies");

            entity.HasKey(c => c.Id);

            
            entity.Property(c => c.Name)
                .IsRequired()
                .HasMaxLength(300);

            entity.Property(c => c.Language)
                .HasMaxLength(100);

            entity.Property(c => c.Country)
                .HasMaxLength(200);

            entity.Property(c => c.Postcode)
                .HasMaxLength(50);

            entity.Property(c => c.City)
                .HasMaxLength(200);

            entity.Property(c => c.Street)
                .HasMaxLength(300);

            entity.Property(c => c.HouseNo)
                .HasMaxLength(50);

            entity.Property(c => c.Website)
                .HasMaxLength(1000);

            
            entity.Property(c => c.Status)
                .IsRequired(false);

            
            entity.Property(c => c.ImpressumUrl)
                .HasMaxLength(1000);

            entity.Property(c => c.LegalName)
                .HasMaxLength(500);

            entity.Property(c => c.PostalAddress)
                .HasMaxLength(1000);

            entity.Property(c => c.Handelsregister)
                .HasMaxLength(500);

            entity.Property(c => c.VatNumber)
                .HasMaxLength(200);

            entity.Property(c => c.Phone)
                .HasMaxLength(100);

            entity.Property(c => c.Email)
                .HasMaxLength(300);

            entity.Property(c => c.ResponsiblePerson)
                .HasMaxLength(500);

            
            entity.Property(c => c.RawJson)
                .HasColumnType("text");

            
            entity.Property(c => c.CreatedAt)
                .IsRequired();

            entity.Property(c => c.UpdatedAt)
                .IsRequired();
        });
    }
}
